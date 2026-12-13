"""Transaction boundaries and optimistic locking for two-device use."""

import os
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import create_engine, delete, insert, select, update
from sqlalchemy.exc import IntegrityError

from .domain import TORONTO, Record
from .schema import audit, entries, metadata, parties, profile


def root():
    return Path(os.environ.get("CLINIC_DATA", "data")).resolve()


def connect(url=None):
    if not url:
        url = os.getenv("DATABASE_URL")
    if not url:
        from alembic.command import upgrade
        from alembic.config import Config

        if not (root() / "clinic.db").exists():
            upgrade(Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), "head")
        root().mkdir(parents=True, exist_ok=True, mode=0o700)
        url = f"sqlite:///{root()}/clinic.db"
    engine = create_engine(url.replace("postgresql://", "postgresql+psycopg://", 1), pool_pre_ping=True)
    if engine.dialect.name == "sqlite":
        metadata.create_all(engine)
    return engine


def all_parties(conn):
    return {
        p.id: dict(p) for p in conn.execute(select(parties).order_by(parties.c.normalized)).mappings()
    }


def save_party(conn, kind, name, rate, details, active=True, pid=None):
    name = " ".join(name.split())
    if not name or len(name) > 100:
        raise ValueError("Enter a name up to 100 characters long.")
    values = dict(
        kind=kind, name=name, normalized=name.casefold(), rate=rate, details=details, active=active
    )
    try:
        if pid is None:
            return conn.execute(insert(parties).values(**values)).inserted_primary_key[0]
        conn.execute(update(parties).where(parties.c.id == pid).values(**values))
        return pid
    except IntegrityError as exc:
        raise ValueError("That name already exists. Check Settings for archived names.") from exc


def settings(conn):
    return conn.scalar(select(profile.c.details)) or {}


def save_settings(conn, details):
    conn.execute(delete(profile))
    conn.execute(insert(profile).values(id=1, details=details))


def records(conn):
    return {
        row.id: (Record.model_validate(row.record), row.version)
        for row in conn.execute(select(entries).order_by(entries.c.day.desc(), entries.c.id))
    }


def duplicate(existing, r, ignore=None):
    for key, (other, _) in existing.items():
        if key == ignore or r.kind != other.kind or r.party != other.party:
            continue
        if r.kind == "annual" and r.day.year == other.day.year:
            return key
        if r.kind == "expense" and (r.day, r.vendor.lower(), r.amount) == (
            other.day,
            other.vendor.lower(),
            other.amount,
        ):
            return key
        if r.kind == "shift" and (r.day, r.minutes, r.rate) == (other.day, other.minutes, other.rate):
            return key
        if r.kind == "pay" and (r.start, r.end) == (other.start, other.end):
            return key
    return None


def change(conn, record: Record | None, uid=None, version=None):
    before = None
    after = record.model_dump(mode="json") if record else None
    if uid:
        before = conn.scalar(select(entries.c.record).where(entries.c.id == uid))
    if record:
        annual_key = f"{record.party}-{record.day.year}" if record.kind == "annual" else None
        values = dict(
            record=after,
            day=record.day,
            party=record.party,
            annual_key=annual_key,
            version=(version or 0) + 1,
        )
        try:
            if not uid:
                uid = uuid4().hex
                conn.execute(insert(entries).values(id=uid, **values))
            else:
                check_version(conn, update(entries).values(**values), uid, version)
        except IntegrityError as exc:
            raise ValueError(
                "This employer already has an annual total. Edit it in Hours History."
            ) from exc
    else:
        check_version(conn, delete(entries), uid, version)
    action = "Added" if not before else ("Updated" if after else "Removed")
    conn.execute(
        insert(audit).values(
            entry=uid,
            action=action,
            timestamp=datetime.now(TORONTO).isoformat(timespec="seconds"),
            before=before,
            after=after,
        )
    )
    return uid


def check_version(conn, statement, uid, version):
    if conn.execute(statement.where(entries.c.id == uid, entries.c.version == version)).rowcount != 1:
        raise ValueError("This entry changed on another device. Refresh and try again.")
