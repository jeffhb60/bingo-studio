"""Isolated migrated databases for the same persistence tests on both engines."""

import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import URL, make_url
from sqlalchemy.schema import CreateSchema, DropSchema

from bingo_studio.infrastructure.db.connection import create_database_engine

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def database_url_for_test(tmp_path, request):
    """Use a disposable schema per PostgreSQL test, never migrate a shared schema."""
    raw = os.environ.get("BINGO_TEST_POSTGRES_URL")
    if raw is None or request.node.get_closest_marker("sqlite_only"):
        yield URL.create("sqlite", database=str(tmp_path / "acceptance.db"))
        return

    url = make_url(raw)
    if url.drivername != "postgresql+psycopg" or url.database != "bingo_test":
        raise ValueError("BINGO_TEST_POSTGRES_URL must target a dedicated bingo_test database.")
    schema = f"bingo_test_{uuid4().hex}"
    admin = create_database_engine(url)
    try:
        with admin.begin() as connection:
            connection.execute(CreateSchema(schema))
        try:
            # Only our generated schema is on the search path. Preserve no caller-provided
            # options that could redirect migration DDL to another schema.
            yield url.update_query_dict(
                {
                    "options": (
                        f"-csearch_path={schema} -cstatement_timeout=30000 -clock_timeout=15000"
                    )
                }
            )
        finally:
            with admin.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))
    finally:
        admin.dispose()


@pytest.fixture
def isolated_database(database_url_for_test):
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["database_url"] = database_url_for_test
    command.upgrade(config, "head")
    engine = create_database_engine(database_url_for_test)
    try:
        yield database_url_for_test, engine, config
    finally:
        engine.dispose()
