"""Exercise the frozen migration, ORM mapping and actual SQLite constraints."""

from io import StringIO
from pathlib import Path
from random import Random
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete, inspect, select, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import IntegrityError

from bingo_studio.domain.rounds import Round
from bingo_studio.domain.snapshots import restore_round, serialize_round
from bingo_studio.domain.standard import standard_bingo
from bingo_studio.infrastructure.db.connection import (
    DEFAULT_DATABASE_URL,
    create_database_engine,
    create_session_factory,
    database_url,
)
from bingo_studio.infrastructure.db.models import (
    Base,
    CommandReceiptRow,
    GameDefinitionRow,
    GameRoundRow,
    GameSessionRow,
    GameVersionRow,
    UserPreferenceRow,
    UserRow,
)

ROOT = Path(__file__).resolve().parents[2]


def migration_config(url, output_buffer=None):
    config = Config(str(ROOT / "alembic.ini"), output_buffer=output_buffer)
    config.attributes["database_url"] = url
    return config


@pytest.fixture
def migrated_database(tmp_path):
    url = URL.create("sqlite", database=str(tmp_path / "test.db"))
    config = migration_config(url)
    command.upgrade(config, "head")
    engine = create_database_engine(url)
    try:
        yield engine, config
    finally:
        engine.dispose()


@pytest.fixture
def stored_round(migrated_database):
    engine, _ = migrated_database
    factory = create_session_factory(engine)
    owner, other, definition_id, version_id, session_id, round_id = (uuid4() for _ in range(6))
    state = Round.start(standard_bingo(), rng=Random(5))
    for _ in range(10):
        _, state = state.draw()
    snapshot = serialize_round(state)
    with factory.begin() as db:
        db.add_all(
            [
                UserRow(
                    id=owner,
                    username="Owner",
                    username_key="owner",
                    password_hash="test-only",
                    enabled=True,
                    created_at_us=1,
                ),
                UserRow(
                    id=other,
                    username="Other",
                    username_key="other",
                    password_hash="test-only",
                    enabled=True,
                    created_at_us=1,
                ),
            ]
        )
        db.flush()
        db.add(GameDefinitionRow(id=definition_id, owner_id=owner, created_at_us=1))
        db.flush()
        db.add(
            GameVersionRow(
                id=version_id,
                definition_id=definition_id,
                version_number=1,
                definition_data=snapshot["definition"],
                created_at_us=1,
            )
        )
        db.flush()
        db.add(
            GameSessionRow(
                id=session_id,
                owner_id=owner,
                version_id=version_id,
                revision=10,
                created_at_us=1,
                updated_at_us=2,
            )
        )
        db.flush()
        db.add(
            GameRoundRow(
                id=round_id,
                session_id=session_id,
                round_number=1,
                snapshot=snapshot,
                created_at_us=1,
                updated_at_us=2,
            )
        )
    return factory, owner, other, definition_id, version_id, session_id, round_id, state


def test_database_url_configuration(monkeypatch):
    monkeypatch.delenv("BINGO_DATABASE_URL", raising=False)
    assert database_url() == DEFAULT_DATABASE_URL
    monkeypatch.setenv("BINGO_DATABASE_URL", "sqlite://")
    assert database_url() == "sqlite://"
    with pytest.raises(ValueError, match="database URLs"):
        create_database_engine("mysql://localhost/test")


def test_migration_matches_metadata_and_downgrade(migrated_database):
    engine, config = migrated_database
    assert set(inspect(engine).get_table_names()) == set(Base.metadata.tables) | {"alembic_version"}
    command.check(config)
    command.upgrade(config, "head")  # repeat is a no-op
    engine.dispose()
    command.downgrade(config, "base")
    assert set(inspect(engine).get_table_names()) <= {"alembic_version"}
    engine.dispose()
    command.upgrade(config, "head")
    command.check(config)


def test_sqlite_foreign_keys_enabled_on_each_connection(migrated_database):
    engine, _ = migrated_database
    with engine.connect() as first, engine.connect() as second:
        assert first.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
        assert second.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
    assert engine.hide_parameters


def test_postgresql_offline_migration_compiles():
    output = StringIO()
    config = migration_config("postgresql+psycopg://localhost/bingo_test", output)
    command.upgrade(config, "head", sql=True)
    sql = output.getvalue()
    for table in Base.metadata.tables:
        assert f"CREATE TABLE {table}" in sql
    assert "UUID" in sql
    assert "fk_receipt_session_owner" in sql
    assert "ON DELETE RESTRICT" in sql


def test_round_snapshot_survives_new_database_session(stored_round):
    factory, _, _, _, version, session, round_id, state = stored_round
    with factory() as db:
        saved = db.get(GameRoundRow, round_id)
        assert saved is not None
        assert "snapshot" in inspect(saved).unloaded
        restored = restore_round(saved.snapshot)
        assert restored == state
        assert restored.draw() == state.draw()
        row = db.get(GameSessionRow, session)
        assert row is not None
        assert row.version_id == version
        assert row.revision == 10


@pytest.mark.parametrize(
    "kind",
    [
        "scope",
        "missing_owner",
        "duplicate_username",
        "preference",
        "version",
        "duplicate_version",
        "revision",
        "round_number",
        "duplicate_round",
        "receipt_owner",
    ],
)
def test_database_rejects_invalid_state(stored_round, kind):
    factory, owner, other, definition, version, session, _, state = stored_round
    invalid = {
        "scope": GameDefinitionRow(
            id=uuid4(), owner_id=owner, shared_key="classic", created_at_us=1
        ),
        "missing_owner": GameDefinitionRow(id=uuid4(), owner_id=uuid4(), created_at_us=1),
        "duplicate_username": UserRow(
            id=uuid4(),
            username="OWNER",
            username_key="owner",
            password_hash="test-only",
            enabled=True,
            created_at_us=1,
        ),
        "preference": UserPreferenceRow(
            user_id=owner, site_title="Bingo", tagline="", accent="blue", history_limit=51
        ),
        "version": GameVersionRow(
            id=uuid4(),
            definition_id=definition,
            version_number=0,
            definition_data={},
            created_at_us=1,
        ),
        "duplicate_version": GameVersionRow(
            id=uuid4(),
            definition_id=definition,
            version_number=1,
            definition_data={},
            created_at_us=1,
        ),
        "revision": GameSessionRow(
            id=uuid4(),
            owner_id=owner,
            version_id=version,
            revision=-1,
            created_at_us=1,
            updated_at_us=1,
        ),
        "round_number": GameRoundRow(
            id=uuid4(),
            session_id=session,
            round_number=0,
            snapshot=serialize_round(state),
            created_at_us=1,
            updated_at_us=1,
        ),
        "duplicate_round": GameRoundRow(
            id=uuid4(),
            session_id=session,
            round_number=1,
            snapshot=serialize_round(state),
            created_at_us=1,
            updated_at_us=1,
        ),
        "receipt_owner": CommandReceiptRow(
            session_id=session,
            actor_id=other,
            request_id=uuid4(),
            command="draw",
            expected_revision=10,
            payload_digest="a" * 64,
            outcome={},
            created_at_us=1,
        ),
    }[kind]
    with pytest.raises(IntegrityError), factory.begin() as db:
        db.add(invalid)


def test_receipt_identity_and_session_delete_cascade(stored_round):
    factory, owner, _, _, _, session, round_id, _ = stored_round
    request = uuid4()

    def receipt():
        return CommandReceiptRow(
            session_id=session,
            actor_id=owner,
            request_id=request,
            command="draw",
            expected_revision=10,
            payload_digest="a" * 64,
            outcome={"revision": 11},
            created_at_us=2,
        )

    with factory.begin() as db:
        db.add(receipt())
    with pytest.raises(IntegrityError), factory.begin() as db:
        db.add(receipt())
    with factory.begin() as db:
        db.execute(delete(GameSessionRow).where(GameSessionRow.id == session))
    with factory() as db:
        assert db.get(GameRoundRow, round_id) is None
        assert db.scalars(select(CommandReceiptRow)).all() == []


def test_referenced_game_version_cannot_be_deleted(stored_round):
    factory, _, _, _, version, _, _, _ = stored_round
    with pytest.raises(IntegrityError), factory.begin() as db:
        db.execute(delete(GameVersionRow).where(GameVersionRow.id == version))
