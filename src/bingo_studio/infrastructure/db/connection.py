"""Explicit engine and session factories; no connections or schema changes on import."""

import os
from typing import Any

from sqlalchemy import create_engine, event
from sqlalchemy.engine import URL, Engine, make_url
from sqlalchemy.orm import Session, sessionmaker

DEFAULT_DATABASE_URL = "sqlite:///bingo-studio.db"


def database_url() -> str:
    return os.environ.get("BINGO_DATABASE_URL", DEFAULT_DATABASE_URL)


def create_database_engine(url: str | URL) -> Engine:
    parsed = make_url(url)
    if parsed.drivername in {"sqlite", "sqlite+pysqlite"}:
        # Python 3.13 sqlite3: use PEP 249 transaction control rather than legacy mode.
        engine = create_engine(parsed, hide_parameters=True, connect_args={"autocommit": False})

        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection: Any, _: Any) -> None:
            # SQLite requires this PRAGMA outside a transaction, on every connection.
            original = connection.autocommit
            connection.autocommit = True
            try:
                cursor = connection.cursor()
                try:
                    cursor.execute("PRAGMA foreign_keys=ON")
                finally:
                    cursor.close()
            finally:
                connection.autocommit = original

        return engine
    if parsed.drivername == "postgresql+psycopg":
        return create_engine(parsed, hide_parameters=True, pool_pre_ping=True)
    raise ValueError("Use sqlite, sqlite+pysqlite, or postgresql+psycopg database URLs.")


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)
