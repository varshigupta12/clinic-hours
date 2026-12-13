"""Run against the same database as the web and scheduler processes."""

import os

from alembic import context
from sqlalchemy import create_engine

from clinic_hours.db import root
from clinic_hours.schema import metadata

url = os.environ.get("DATABASE_URL")
if not url:
    root().mkdir(parents=True, exist_ok=True, mode=0o700)
    url = f"sqlite:///{root()}/clinic.db"
engine = create_engine(url.replace("postgresql://", "postgresql+psycopg://", 1))
with engine.connect() as connection:
    context.configure(
        connection=connection, target_metadata=metadata, render_as_batch=engine.dialect.name == "sqlite"
    )
    with context.begin_transaction():
        context.run_migrations()
