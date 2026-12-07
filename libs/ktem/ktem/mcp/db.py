from ktem.db.engine import engine
from sqlalchemy import JSON, Column, String
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


class BaseMCPTable(Base):
    """Base table to store MCP server configurations"""

    __abstract__ = True

    name = Column(String(255), primary_key=True)
    config = Column(JSON, default={})  # Full JSON config for the MCP server


class MCPTable(BaseMCPTable):
    __tablename__ = "mcp_table"


if engine.dialect.name == "sqlite":
    MCPTable.metadata.create_all(engine)
