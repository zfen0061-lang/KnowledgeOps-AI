from typing import Optional

from ktem.db.engine import engine
from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel


# TODO: simplify with using SQLAlchemy directly
class Index(SQLModel, table=True):
    __table_args__ = {"extend_existing": True}
    __tablename__ = "ktem__index"  # type: ignore

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(unique=True, max_length=255)
    index_type: str = Field(max_length=255)
    config: dict = Field(default={}, sa_column=Column(JSON))


if engine.dialect.name == "sqlite":
    Index.metadata.create_all(engine, tables=[Index.__table__])
