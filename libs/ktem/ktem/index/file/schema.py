"""Tables belonging to a single Kotaemon file collection."""

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Column,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy.orm import declarative_base
from tzlocal import get_localzone


def file_models(index_id: int, private: bool):
    prefix = f"index__{int(index_id)}"
    base = declarative_base()

    def created():
        return datetime.now(get_localzone())

    class Source(base):
        __tablename__ = f"{prefix}__source"
        __table_args__ = (
            UniqueConstraint("name", "user", name=f"uq_{prefix}_source_owner")
            if private
            else UniqueConstraint("name", name=f"uq_{prefix}_source_name"),
        )
        id = Column(String(128), primary_key=True, default=lambda: str(uuid.uuid4()))
        name = Column(String(512))
        path = Column(Text)
        size = Column(BigInteger, default=0)
        date_created = Column(
            DateTime(timezone=True).with_variant(DATETIME(fsp=6), "mysql"),
            default=created,
        )
        user = Column(String(128), default="", index=True)
        note = Column(MutableDict.as_mutable(JSON), default=dict)

    class IndexTable(base):
        __tablename__ = f"{prefix}__index"
        __table_args__ = (
            Index(f"ix_{prefix}_source_relation", "source_id", "relation_type"),
        )
        id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
        source_id = Column(String(128))
        target_id = Column(String(128))
        relation_type = Column(String(24))
        user = Column(String(128), default="")

    class FileGroup(base):
        __tablename__ = f"{prefix}__group"
        __table_args__ = (
            UniqueConstraint("name", "user", name=f"uq_{prefix}_group_owner"),
        )
        id = Column(String(128), primary_key=True, default=lambda: str(uuid.uuid4()))
        date_created = Column(
            DateTime(timezone=True).with_variant(DATETIME(fsp=6), "mysql"),
            default=created,
        )
        name = Column(String(512))
        user = Column(String(128), default="")
        data = Column(MutableDict.as_mutable(JSON), default=lambda: {"files": []})

    return Source, IndexTable, FileGroup
