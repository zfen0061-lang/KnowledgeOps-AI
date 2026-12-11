"""Transactional research persistence on the application database."""

import time
from contextlib import contextmanager
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from sqlalchemy import create_engine, delete, func, inspect, or_, select, text, update
from sqlalchemy.engine import URL
from sqlalchemy.exc import IntegrityError
from sqlalchemy.pool import NullPool

from ktem.db.upsert import upsert
from ktem.db.access import checked_owner

from .financials import Fact
from .schema import facts, imports, reports, research_metadata, sec_sync, watchlist
from .sec import Company, Filing


class ResearchStore:
    def __init__(self, bind=None):
        if bind is None:
            from ktem.db.engine import engine
            from theflow.settings import settings

            bind = (
                settings.KH_USER_DATA_DIR / "research.sqlite3"
                if engine.dialect.name == "sqlite"
                else engine
            )
        if isinstance(bind, Path):
            bind = create_engine(
                URL.create("sqlite", database=str(bind)),
                connect_args={"timeout": 30},
                poolclass=NullPool,
            )
        self.engine = bind
        self._lock_engine = (
            create_engine(bind.url, poolclass=NullPool, hide_parameters=True)
            if bind.dialect.name == "mysql"
            else None
        )
        if bind.dialect.name == "sqlite":
            # Compatibility for the local legacy/test backend. MySQL uses Alembic.
            research_metadata.create_all(bind)
            with bind.begin() as conn:
                for table, names in ((facts, ("form", "frame")), (imports, ("lease",))):
                    columns = {
                        col["name"] for col in inspect(conn).get_columns(table.name)
                    }
                    for name in names:
                        if name not in columns:
                            conn.execute(
                                text(f"ALTER TABLE {table.name} ADD COLUMN {name} TEXT")
                            )

    def watch(self, owner: str, company: Company):
        checked_owner(owner)
        with self.engine.begin() as conn:
            upsert(
                conn,
                watchlist,
                [dict(owner=owner, **asdict(company))],
                lambda incoming: [("ticker", incoming.ticker), ("name", incoming.name)],
            )

    def unwatch(self, owner: str, cik: int):
        checked_owner(owner)
        with self.engine.begin() as conn:
            conn.execute(
                delete(watchlist).where(
                    watchlist.c.owner == owner, watchlist.c.cik == cik
                )
            )

    def companies(self, owner: str) -> list[Company]:
        checked_owner(owner)
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(watchlist.c.cik, watchlist.c.ticker, watchlist.c.name)
                .where(watchlist.c.owner == owner)
                .order_by(watchlist.c.ticker)
            )
            return [Company(*row) for row in rows]

    def reserve_import(self, owner: str, index_id: int, filing: Filing) -> str | None:
        checked_owner(owner)
        now = int(time.time())
        lease = uuid4().hex
        key = (
            imports.c.owner == owner,
            imports.c.index_id == index_id,
            imports.c.accession == filing.accession,
        )
        fields = asdict(filing)
        fields.pop("ticker", None)  # Tickers are search metadata for the indexed file.
        with self.engine.begin() as conn:
            try:
                with conn.begin_nested():
                    conn.execute(
                        imports.insert().values(
                            owner=owner,
                            index_id=index_id,
                            **fields,
                            status="importing",
                            updated=now,
                            lease=lease,
                        )
                    )
                return lease
            except IntegrityError:
                row = conn.execute(select(imports.c.status).where(*key)).first()
                if row is None:
                    raise
            result = conn.execute(
                update(imports)
                .where(
                    *key,
                    or_(
                        imports.c.status == "failed",
                        (imports.c.status == "importing")
                        & (imports.c.updated < now - 1800),
                    ),
                )
                .values(status="importing", updated=now, error=None, lease=lease)
            )
            return lease if result.rowcount == 1 else None

    @contextmanager
    def import_lock(self, owner, index_id, accession):
        """Keep active file indexing exclusive across MySQL processes."""
        checked_owner(owner)
        if self._lock_engine is None:
            yield True
            return
        key = sha256(
            f"{self.engine.url.database}|{owner}|{index_id}|{accession}".encode()
        ).hexdigest()
        with self._lock_engine.connect() as conn:
            acquired = conn.scalar(text("SELECT GET_LOCK(:key, 0)"), {"key": key}) == 1
            try:
                yield acquired
            finally:
                if acquired:
                    conn.execute(text("SELECT RELEASE_LOCK(:key)"), {"key": key})

    def claim_import(self, owner: str, index_id: int, filing: Filing) -> bool:
        return self.reserve_import(owner, index_id, filing) is not None

    def finish_import(
        self, owner, index_id, accession, file_id=None, error=None, lease=None
    ):
        checked_owner(owner)
        stmt = update(imports).where(
            imports.c.owner == owner,
            imports.c.index_id == index_id,
            imports.c.accession == accession,
            imports.c.status == "importing",
        )
        if lease is not None:
            stmt = stmt.where(imports.c.lease == lease)
        with self.engine.begin() as conn:
            result = conn.execute(
                stmt.values(
                    file_id=file_id,
                    status="failed" if error else "imported",
                    updated=int(time.time()),
                    error=error,
                    lease=None,
                )
            )
            return result.rowcount == 1

    def imports(self, owner, index_id, cik) -> list[dict]:
        checked_owner(owner)
        with self.engine.connect() as conn:
            return [
                dict(row)
                for row in conn.execute(
                    select(imports).where(
                        imports.c.owner == owner,
                        imports.c.index_id == index_id,
                        imports.c.cik == cik,
                    )
                ).mappings()
            ]

    def save_facts(self, observations: list[Fact]):
        with self.engine.begin() as conn:
            upsert(
                conn,
                facts,
                [asdict(fact) for fact in observations],
                lambda incoming: [
                    ("form", func.coalesce(facts.c.form, incoming.form)),
                    ("frame", func.coalesce(facts.c.frame, incoming.frame)),
                ],
            )

    def facts(self, cik: int) -> list[Fact]:
        with self.engine.connect() as conn:
            query = (
                select(facts)
                .where(facts.c.cik == cik)
                .order_by(
                    facts.c.concept,
                    facts.c.end,
                    facts.c.start,
                    facts.c.filed,
                    facts.c.accession,
                    facts.c.value,
                )
            )
            return [Fact(**row) for row in conn.execute(query).mappings()]

    def save_report(self, owner: str, cik: int, title: str, markdown: str) -> int:
        checked_owner(owner)
        with self.engine.begin() as conn:
            return conn.execute(
                reports.insert().values(
                    owner=owner,
                    cik=cik,
                    title=title,
                    markdown=markdown,
                )
            ).inserted_primary_key[0]

    def reports(self, owner: str, cik: int) -> list[tuple[str, int]]:
        checked_owner(owner)
        with self.engine.connect() as conn:
            return [
                (f"{r.created} · {r.title}", r.id)
                for r in conn.execute(
                    select(reports.c.id, reports.c.title, reports.c.created)
                    .where(
                        reports.c.owner == owner,
                        reports.c.cik == cik,
                    )
                    .order_by(reports.c.id.desc())
                )
            ]

    def report(self, owner: str, report_id: int) -> str:
        checked_owner(owner)
        with self.engine.connect() as conn:
            return (
                conn.scalar(
                    select(reports.c.markdown).where(
                        reports.c.owner == owner,
                        reports.c.id == report_id,
                    )
                )
                or ""
            )

    def sync_status(self, owner: str, cik: int) -> dict:
        checked_owner(owner)
        with self.engine.connect() as conn:
            row = (
                conn.execute(
                    select(sec_sync).where(
                        sec_sync.c.owner == owner,
                        sec_sync.c.cik == cik,
                    )
                )
                .mappings()
                .first()
            )
            return dict(row) if row else {}

    def record_sync(self, owner: str, cik: int, now: int, error: str | None = None):
        checked_owner(owner)
        key = (sec_sync.c.owner == owner, sec_sync.c.cik == cik)
        with self.engine.begin() as conn:
            upsert(
                conn,
                sec_sync,
                [
                    dict(
                        owner=owner,
                        cik=cik,
                        last_attempt=now,
                        failures=0,
                    )
                ],
            )
            current = conn.execute(select(sec_sync).where(*key).with_for_update()).one()
            if now < current.last_attempt:
                return
            delay = min(86400, 3600 << min(current.failures, 5))
            conn.execute(
                update(sec_sync)
                .where(*key)
                .values(
                    last_attempt=now,
                    last_success=current.last_success if error else now,
                    failures=current.failures + 1 if error else 0,
                    retry_after=now + delay if error else None,
                    error=error,
                )
            )
