from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    func,
)
from sqlalchemy.dialects.mysql import LONGTEXT

research_metadata = MetaData()
ID = String(128)
ACCESSION = String(24)
ISO_DATE = String(10)

watchlist = Table(
    "watchlist",
    research_metadata,
    Column("owner", ID, primary_key=True),
    Column("cik", Integer, primary_key=True),
    Column("ticker", String(32), nullable=False),
    Column("name", String(255), nullable=False),
)
imports = Table(
    "imports",
    research_metadata,
    Column("owner", ID, primary_key=True),
    Column("index_id", Integer, primary_key=True),
    Column("accession", ACCESSION, primary_key=True),
    Column("cik", Integer, nullable=False),
    Column("company", String(255)),
    Column("form", String(16)),
    Column("filed", ISO_DATE),
    Column("period", ISO_DATE),
    Column("url", Text),
    Column("file_id", ID),
    Column("status", String(16), nullable=False),
    Column("updated", BigInteger, nullable=False),
    Column("error", Text),
    Column("lease", String(32)),
    Index("ix_imports_owner_index_cik", "owner", "index_id", "cik"),
)
facts = Table(
    "facts",
    research_metadata,
    Column("cik", Integer, primary_key=True, autoincrement=False),
    Column("metric", String(64), nullable=False),
    Column("concept", String(200), primary_key=True),
    Column("value", BigInteger, primary_key=True, autoincrement=False),
    Column("unit", String(16), primary_key=True),
    Column("fy", Integer),
    Column("fp", String(16)),
    Column("start", ISO_DATE, primary_key=True),
    Column("end", ISO_DATE, primary_key=True),
    Column("filed", ISO_DATE, nullable=False),
    Column("accession", ACCESSION, primary_key=True),
    Column("form", String(16)),
    Column("frame", String(40)),
    Index("ix_facts_cik_concept_end", "cik", "concept", "end"),
)
reports = Table(
    "reports",
    research_metadata,
    Column("id", BigInteger().with_variant(Integer, "sqlite"), primary_key=True),
    Column("owner", ID, nullable=False),
    Column("cik", Integer, nullable=False),
    Column("title", String(255), nullable=False),
    Column("markdown", Text().with_variant(LONGTEXT, "mysql"), nullable=False),
    Column(
        "created", DateTime, nullable=False, server_default=func.current_timestamp()
    ),
    Index("ix_reports_owner_cik_id", "owner", "cik", "id"),
)
sec_sync = Table(
    "sec_sync",
    research_metadata,
    Column("owner", ID, primary_key=True),
    Column("cik", Integer, primary_key=True),
    Column("last_attempt", BigInteger, nullable=False),
    Column("last_success", BigInteger),
    Column("failures", Integer, nullable=False),
    Column("retry_after", BigInteger),
    Column("error", Text),
)
