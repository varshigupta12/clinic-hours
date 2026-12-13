"""Persistent schema. Every change after 0001 gets a new Alembic migration."""

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    Date,
    ForeignKey,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    UniqueConstraint,
)

metadata = MetaData()
parties = Table(
    "parties",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("kind", String, nullable=False),
    Column("name", String, nullable=False),
    Column("normalized", String, nullable=False),
    Column("rate", Numeric(10, 2), nullable=False),
    Column("details", JSON, nullable=False),
    Column("active", Boolean, nullable=False),
    UniqueConstraint("kind", "normalized"),
)
profile = Table(
    "profile",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("details", JSON, nullable=False),
)
entries = Table(
    "entries",
    metadata,
    Column("id", String, primary_key=True),
    Column("party", Integer, ForeignKey("parties.id")),
    Column("day", Date, nullable=False, index=True),
    Column("annual_key", String, unique=True),
    Column("record", JSON, nullable=False),
    Column("version", Integer, nullable=False),
)
audit = Table(
    "audit",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("entry", String, nullable=False),
    Column("action", String, nullable=False),
    Column("timestamp", String, nullable=False),
    Column("before", JSON),
    Column("after", JSON),
)
invoices = Table(
    "invoices",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("party", Integer, ForeignKey("parties.id"), nullable=False),
    Column("month", String, nullable=False),
    Column("revision", Integer, nullable=False),
    Column("snapshot", JSON, nullable=False),
    Column("status", String, nullable=False),
    Column("file", String),
    Column("paid", Date),
    UniqueConstraint("party", "month", "revision"),
)
