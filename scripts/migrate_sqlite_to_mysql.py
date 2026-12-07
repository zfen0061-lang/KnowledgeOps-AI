"""Copy a stopped KnowledgeOps SQLite workspace into a migrated MySQL schema."""

import argparse
import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path

from sqlalchemy import (
    JSON,
    DateTime,
    MetaData,
    Table,
    create_engine,
    func,
    inspect,
    select,
    tuple_,
)
from sqlalchemy.exc import SQLAlchemyError

from ktem.db.schema import application_metadata
from ktem.db.upsert import upsert
from ktem.index.file.schema import file_models
from kotaemon.storages.docstores.mysql_fulltext import CJK, chunks


def readonly(path):
    return create_engine(
        "sqlite://",
        creator=lambda: sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True),
    )


def batches(rows, size=150):
    while batch := rows.fetchmany(size):
        yield batch


def normalize(value, column):
    if isinstance(column.type, DateTime) and isinstance(value, str):
        return datetime.fromisoformat(value)
    if isinstance(column.type, JSON) and isinstance(value, str):
        return json.loads(value)
    return value


def transfer(conn, table, rows):
    keys = [col.name for col in table.primary_key.columns]
    identities = [tuple(row[key] for key in keys) for row in rows]
    if len(set(identities)) != len(identities):
        raise ValueError(f"{table.name}: duplicate source primary key")
    upsert(conn, table, rows)
    target = {
        tuple(row[key] for key in keys): row
        for row in conn.execute(
            select(table).where(tuple_(*(table.c[key] for key in keys)).in_(identities))
        ).mappings()
    }
    for key, row in zip(identities, rows):
        observed = target.get(key)
        if observed is None or any(
            observed[name] != value for name, value in row.items()
        ):
            # Include a table and the failing batch only. Older model configs may contain keys.
            raise ValueError(
                f"{table.name}: conflicting destination record or failed read-back"
            )
    return len(target)


def copy_table(conn, source, target, default_owner=None):
    legacy = Table(target.name, MetaData(), autoload_with=source)
    unknown = set(legacy.c.keys()) - set(target.c.keys())
    if unknown:
        raise ValueError(
            f"{target.name}: unmapped source columns: {', '.join(sorted(unknown))}"
        )
    # Read the original values without a reflected JSON result processor, so a TEXT
    # column and a declared SQLite JSON column follow the same conversion.
    rows = source.exec_driver_sql(f'SELECT * FROM "{target.name}"').mappings()
    verified = 0
    for batch in batches(rows):
        converted = [
            {name: normalize(value, target.c[name]) for name, value in row.items()}
            for row in batch
        ]
        if default_owner:
            for row in converted:
                for key in ("owner", "user"):
                    if row.get(key) == "default":
                        row[key] = default_owner
        verified += transfer(conn, target, converted)
    return verified


def copy_chunks(conn, path):
    collection = path.stem
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,90}", collection):
        raise ValueError("Invalid SQLite collection file name")
    legacy = readonly(path)
    verified = 0
    try:
        with legacy.connect() as source:
            rows = source.exec_driver_sql("SELECT id, text, metadata FROM chunks")
            for batch in batches(rows):
                verified += transfer(
                    conn,
                    chunks,
                    [
                        dict(
                            collection=collection,
                            doc_id=key,
                            body=body,
                            cjk_body=body if CJK.search(body) else "",
                            metadata=json.loads(meta),
                        )
                        for key, body, meta in batch
                    ],
                )
    finally:
        legacy.dispose()
    return verified


def migrate(source_data, engine, assign_default_to=None):
    if engine.dialect.name != "mysql":
        raise ValueError("Migration requires a MySQL destination.")
    source_dir = source_data / "user_data"
    sqlite_main = source_dir / "sql.db"
    if not sqlite_main.is_file():
        raise FileNotFoundError(f"Source main database missing: {sqlite_main}")
    lookup = {
        table.name: table
        for metadata in application_metadata()
        for table in metadata.tables.values()
    }
    main = readonly(sqlite_main)
    research_file = source_dir / "research.sqlite3"
    research = readonly(research_file) if research_file.is_file() else None
    counts = {}
    try:
        with main.connect() as source:
            names = set(inspect(source).get_table_names())
            if "ktem__index" in names:
                for index_id, config in source.exec_driver_sql(
                    "SELECT id, config FROM ktem__index"
                ):
                    private = (json.loads(config) if config else {}).get(
                        "private", False
                    )
                    models = file_models(index_id, private)
                    unknown = {m.__tablename__ for m in models} - names
                    if unknown:
                        raise ValueError(
                            f"Collection {index_id} is missing tables: {', '.join(sorted(unknown))}"
                        )
                    models[0].metadata.create_all(engine, checkfirst=True)
                    lookup.update((m.__tablename__, m.__table__) for m in models)
            unknown_tables = names - lookup.keys()
            if unknown_tables:
                raise ValueError(
                    f"Unmapped main tables: {', '.join(sorted(unknown_tables))}"
                )
            chunk_paths = sorted((source_dir / "docstore").glob("*.sqlite3"))
            for name in names:
                match = re.fullmatch(r"index__(\d+)__index", name)
                if (
                    match
                    and source.exec_driver_sql(
                        f'SELECT 1 FROM "{name}" WHERE relation_type = ? LIMIT 1',
                        ("document",),
                    ).first()
                    and not any(
                        path.stem == f"index_{match[1]}" for path in chunk_paths
                    )
                ):
                    raise ValueError(
                        f"Collection {match[1]} has document relations but no SQLite FTS chunk file."
                    )
            with engine.begin() as dest:
                owner = None
                if assign_default_to:
                    users = lookup["user"]
                    owner = dest.scalar(
                        select(users.c.id).where(
                            users.c.username_lower == assign_default_to.lower().strip(),
                        )
                    )
                    if not owner:
                        raise ValueError(
                            "The destination account for the legacy default owner does not exist."
                        )
                for name in sorted(names):
                    counts[name] = copy_table(dest, source, lookup[name], owner)
                if research is not None:
                    with research.connect() as old_research:
                        for name in sorted(inspect(old_research).get_table_names()):
                            if name not in {
                                "watchlist",
                                "imports",
                                "facts",
                                "reports",
                                "sec_sync",
                            }:
                                raise ValueError(f"Unmapped research table: {name}")
                            counts[name] = copy_table(
                                dest, old_research, lookup[name], owner
                            )
                for path in chunk_paths:
                    counts[f"document_chunks/{path.stem}"] = copy_chunks(dest, path)
                for name in names:
                    match = re.fullmatch(r"index__(\d+)__index", name)
                    if match:
                        relations = lookup[name]
                        missing = dest.scalar(
                            select(func.count())
                            .select_from(relations)
                            .where(
                                relations.c.relation_type == "document",
                                ~select(chunks.c.doc_id)
                                .where(
                                    chunks.c.collection == f"index_{match[1]}",
                                    chunks.c.doc_id
                                    == relations.c.target_id.collate("utf8mb4_bin"),
                                )
                                .exists(),
                            )
                        )
                        if missing:
                            raise ValueError(
                                f"{name}: {missing} document relations lack migrated chunks"
                            )
        return counts
    finally:
        main.dispose()
        if research is not None:
            research.dispose()


def main():
    from ktem.db.engine import engine

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-data", type=Path, required=True)
    parser.add_argument("--report", type=Path)
    parser.add_argument(
        "--assign-default-to",
        help="Assign legacy default-owned rows to this existing MySQL username",
    )
    args = parser.parse_args()
    try:
        counts = migrate(args.source_data, engine, args.assign_default_to)
        result = {"status": "ok", "verified_source_rows": counts}
    except (ValueError, OSError, sqlite3.Error, SQLAlchemyError) as exc:
        if isinstance(exc, SQLAlchemyError):
            driver = getattr(exc, "orig", None)
            code = getattr(driver, "args", ())
            statement = (getattr(exc, "statement", "") or "").split("\n")[0][:140]
            message = f"{type(exc).__name__}, driver code {code[0] if code and isinstance(code[0], int) else 'unknown'}, statement {statement}"
        else:
            message = str(exc)
        result = {"status": "failed", "reason": message}
    output = json.dumps(result, ensure_ascii=False, indent=2)
    print(output)
    if args.report:
        args.report.write_text(output + "\n", encoding="utf-8")
    return int(result["status"] != "ok")


if __name__ == "__main__":
    raise SystemExit(main())
