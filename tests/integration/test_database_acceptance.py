"""Prove the selected backend and migration are real, not an implicit SQLite fallback."""

import os

from sqlalchemy import inspect, text

from bingo_studio.infrastructure.db.models import Base


def test_acceptance_backend_and_isolation(isolated_database):
    _, engine, _ = isolated_database
    assert engine.hide_parameters
    assert set(inspect(engine).get_table_names()) == set(Base.metadata.tables) | {"alembic_version"}
    with engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == (
            "0002"
        )
        if os.environ.get("BINGO_TEST_POSTGRES_URL") is not None:
            assert engine.dialect.name == "postgresql"
            schema = connection.execute(text("SELECT current_schema()")).scalar_one()
            assert schema.startswith("bingo_test_")
            assert connection.execute(text("SELECT current_schemas(false)")).scalar_one() == [
                schema
            ]
            assert connection.execute(text("SHOW transaction_isolation")).scalar_one() == (
                "read committed"
            )
        else:
            assert engine.dialect.name == "sqlite"
            assert connection.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
