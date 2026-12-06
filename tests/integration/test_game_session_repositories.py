"""Real migrated SQLite databases; no mocked persistence or credentials."""

from pathlib import Path
from random import Random
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete, select, update
from sqlalchemy.engine import URL

from bingo_studio.domain.games import GameColumn, GameDefinition, GameValidationError
from bingo_studio.domain.rounds import Round
from bingo_studio.domain.snapshots import serialize_definition, serialize_round
from bingo_studio.domain.standard import standard_bingo
from bingo_studio.infrastructure.db.connection import create_database_engine, create_session_factory
from bingo_studio.infrastructure.db.game_repository import GameDefinitionRepository
from bingo_studio.infrastructure.db.models import (
    GameDefinitionRow,
    GameRoundRow,
    GameSessionRow,
    GameVersionRow,
    UserRow,
)
from bingo_studio.infrastructure.db.repository_errors import (
    PersistenceIntegrityError,
    RecordNotFound,
    RevisionConflict,
)
from bingo_studio.infrastructure.db.session_repository import GameSessionRepository

ROOT = Path(__file__).resolve().parents[2]


def custom(name="Friday APPLE"):
    return GameDefinition(
        name, "APPLE", tuple(GameColumn(letter, ("Pear", "7")) for letter in "APPLE"), False
    )


@pytest.fixture
def database(tmp_path):
    url = URL.create("sqlite", database=str(tmp_path / "repo.db"))
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    engine = create_database_engine(url)
    factory = create_session_factory(engine)
    owner, other = uuid4(), uuid4()
    with factory.begin() as db:
        for identity, name in [(owner, "owner"), (other, "other")]:
            db.add(
                UserRow(
                    id=identity,
                    username=name,
                    username_key=name,
                    password_hash="test-only",
                    enabled=True,
                    created_at_us=1,
                )
            )
    try:
        yield url, engine, factory, owner, other
    finally:
        engine.dispose()


@pytest.fixture
def saved_session(database):
    _, _, factory, owner, other = database
    with factory.begin() as db:
        games = GameDefinitionRepository(db)
        version = games.create_private(owner, custom())
        saved = GameSessionRepository(db).create(owner, version.version_id, rng=Random(19))
    return factory, owner, other, version, saved


def test_library_scoping_and_latest_versions(database):
    _, _, factory, owner, other = database
    with factory.begin() as db:
        repo = GameDefinitionRepository(db)
        classic = repo.seed_classic()
        assert classic.definition == standard_bingo()
        assert repo.seed_classic() == classic
        first = repo.create_private(owner, custom())
        second = repo.append_version(owner, first.definition_id, custom("Edited"))
        private_other = repo.create_private(other, custom("Other"))
        assert second.version_number == 2
        assert second.version_id != first.version_id
        assert repo.get_version(owner, first.version_id) == first
        assert set(repo.list_latest(owner)) == {classic, second}
        assert set(repo.list_latest(other)) == {classic, private_other}
        assert repo.get_version(other, classic.version_id) == classic
        for identity, version in [(other, first), (owner, private_other)]:
            with pytest.raises(RecordNotFound):
                repo.get_version(identity, version.version_id)
            with pytest.raises(RecordNotFound):
                repo.append_version(identity, version.definition_id, custom())
        with pytest.raises(RecordNotFound):
            repo.append_version(owner, classic.definition_id, custom())
        with pytest.raises(ValueError, match="owner UUID"):
            repo.list_latest(None)
    with factory() as db:
        assert GameDefinitionRepository(db).seed_classic() == classic


def test_invalid_definition_does_not_create_library(database):
    _, _, factory, owner, _ = database
    with factory.begin() as db:
        repo = GameDefinitionRepository(db)
        with pytest.raises(GameValidationError):
            repo.create_private(owner, None)
        assert repo.list_latest(owner) == ()
        version = repo.create_private(owner, custom())
        with pytest.raises(GameValidationError):
            repo.append_version(owner, version.definition_id, None)
        assert repo.list_latest(owner) == (version,)


def test_corrupt_definition_fails_closed(saved_session):
    factory, owner, _, version, _ = saved_session
    with factory.begin() as db:
        db.execute(
            update(GameVersionRow)
            .where(GameVersionRow.id == version.version_id)
            .values(definition_data={"private": "secret"})
        )
    with factory() as db, pytest.raises(PersistenceIntegrityError, match="invalid") as error:
        GameDefinitionRepository(db).get_version(owner, version.version_id)
    assert "secret" not in str(error.value)


def test_noncanonical_definition_fails_closed(saved_session):
    factory, owner, _, version, _ = saved_session
    data = dict(serialize_definition(version.definition))
    data["name"] = "  Friday APPLE  "
    with factory.begin() as db:
        db.execute(
            update(GameVersionRow)
            .where(GameVersionRow.id == version.version_id)
            .values(definition_data=data)
        )
    with factory() as db, pytest.raises(PersistenceIntegrityError, match="canonical"):
        GameDefinitionRepository(db).get_version(owner, version.version_id)


def test_seed_detects_corrupt_shared_library(database):
    _, _, factory, _, _ = database
    with factory.begin() as db:
        classic = GameDefinitionRepository(db).seed_classic()
        db.execute(
            update(GameVersionRow)
            .where(GameVersionRow.id == classic.version_id)
            .values(definition_data=dict(serialize_definition(custom())))
        )
    with factory() as db, pytest.raises(PersistenceIntegrityError, match="inconsistent"):
        GameDefinitionRepository(db).seed_classic()


def test_seed_detects_missing_version(database):
    _, _, factory, _, _ = database
    with factory.begin() as db:
        db.add(GameDefinitionRow(id=uuid4(), shared_key="classic-bingo", created_at_us=1))
    with factory() as db, pytest.raises(PersistenceIntegrityError, match="inconsistent"):
        GameDefinitionRepository(db).seed_classic()


def test_append_detects_missing_version(database):
    _, _, factory, owner, _ = database
    identity = uuid4()
    with factory.begin() as db:
        db.add(GameDefinitionRow(id=identity, owner_id=owner, created_at_us=1))
    with factory() as db, pytest.raises(PersistenceIntegrityError, match="no definition"):
        GameDefinitionRepository(db).append_version(owner, identity, custom())


def test_exact_restore_after_engine_disposal_and_definition_edit(database):
    url, engine, factory, owner, _ = database
    with factory.begin() as db:
        games = GameDefinitionRepository(db)
        version = games.create_private(owner, custom())
        sessions = GameSessionRepository(db)
        saved = sessions.create(owner, version.version_id, rng=Random(42))
        state = saved.state
        for _ in range(4):
            _, state = state.draw()
        checkpoint = sessions.save_progress(owner, saved.summary.session_id, 0, state)
        games.append_version(owner, version.definition_id, custom("New name"))
    engine.dispose()
    reopened = create_database_engine(url)
    try:
        with create_session_factory(reopened)() as db:
            restored = GameSessionRepository(db).get(owner, saved.summary.session_id)
            assert restored == checkpoint
            assert restored.summary.revision == 1
            assert restored.summary.version_id == version.version_id
            assert restored.state.definition == version.definition
            assert restored.state.history == state.history
            remaining = list(state.deck.calls[state.cursor :])
            actual = []
            resumed = restored.state
            while resumed.statistics.remaining:
                call, resumed = resumed.draw()
                actual.append(call)
            assert actual == remaining
    finally:
        reopened.dispose()


def test_session_owner_scope_and_shared_game(database, saved_session):
    factory, owner, other, version, saved = saved_session
    with factory.begin() as db:
        sessions = GameSessionRepository(db)
        sid = saved.summary.session_id
        classic = GameDefinitionRepository(db).seed_classic()
        public_game = sessions.create(other, classic.version_id)
        assert sessions.list_sessions(other) == (public_game.summary,)
        assert sessions.list_sessions(owner) == (saved.summary,)
        assert "state=" not in repr(saved)
        with pytest.raises(RecordNotFound):
            sessions.create(other, version.version_id)
        with pytest.raises(RecordNotFound):
            sessions.get(other, sid)
        with pytest.raises(RecordNotFound):
            sessions.save_progress(other, sid, 0, saved.state.draw()[1])
        with pytest.raises(RecordNotFound):
            sessions.delete(other, sid, 0)
        assert sessions.get(owner, sid) == saved


def test_checkpoint_validation_and_revision(saved_session):
    factory, owner, _, _, saved = saved_session
    sid = saved.summary.session_id
    with factory.begin() as db:
        repo = GameSessionRepository(db)
        assert repo.save_progress(owner, sid, 0, saved.state) == saved
        with pytest.raises(ValueError, match="revision"):
            repo.save_progress(owner, sid, True, saved.state)
        with pytest.raises(ValueError, match="original deck"):
            repo.save_progress(owner, sid, 0, Round.start(standard_bingo()))
        next_state = saved.state.draw()[1]
        updated = repo.save_progress(owner, sid, 0, next_state)
        assert updated.state == next_state
        assert updated.summary.revision == 1
        with pytest.raises(RevisionConflict):
            repo.save_progress(owner, sid, 0, next_state)
        with pytest.raises(ValueError, match="rewind"):
            repo.save_progress(owner, sid, 1, saved.state)
        with pytest.raises(RevisionConflict):
            repo.delete(owner, sid, 0)
        assert repo.get(owner, sid) == updated


def test_checkpoint_rolls_back_with_caller_transaction(saved_session):
    factory, owner, _, _, saved = saved_session
    sid = saved.summary.session_id
    with pytest.raises(RuntimeError), factory.begin() as db:
        GameSessionRepository(db).save_progress(owner, sid, 0, saved.state.draw()[1])
        raise RuntimeError("abort")
    with factory() as db:
        assert GameSessionRepository(db).get(owner, sid) == saved


def test_session_creation_rolls_back_with_caller_transaction(database):
    _, _, factory, owner, _ = database
    with pytest.raises(RuntimeError), factory.begin() as db:
        version = GameDefinitionRepository(db).create_private(owner, custom())
        GameSessionRepository(db).create(owner, version.version_id)
        raise RuntimeError("abort")
    with factory() as db:
        assert GameDefinitionRepository(db).list_latest(owner) == ()
        assert GameSessionRepository(db).list_sessions(owner) == ()
        assert db.scalars(select(GameRoundRow)).all() == []


def test_delete_is_scoped_and_cascades(saved_session):
    factory, owner, _, _, saved = saved_session
    sid = saved.summary.session_id
    with factory.begin() as db:
        GameSessionRepository(db).delete(owner, sid, 0)
    with factory() as db:
        repo = GameSessionRepository(db)
        assert repo.list_sessions(owner) == ()
        assert db.get(GameRoundRow, saved.round_id) is None
        with pytest.raises(RecordNotFound):
            repo.get(owner, sid)


@pytest.mark.parametrize("kind", ["missing_round", "invalid_snapshot", "mismatched_definition"])
def test_corrupt_round_fails_closed(saved_session, kind):
    factory, owner, _, _, saved = saved_session
    with factory.begin() as db:
        if kind == "missing_round":
            db.execute(delete(GameRoundRow).where(GameRoundRow.id == saved.round_id))
        else:
            data = (
                {}
                if kind == "invalid_snapshot"
                else dict(serialize_round(Round.start(standard_bingo())))
            )
            db.execute(
                update(GameRoundRow).where(GameRoundRow.id == saved.round_id).values(snapshot=data)
            )
    with factory() as db, pytest.raises(PersistenceIntegrityError):
        GameSessionRepository(db).get(owner, saved.summary.session_id)


def test_corrupt_cross_owner_session_fails_closed(saved_session):
    factory, owner, other, _, saved = saved_session
    with factory.begin() as db:
        inaccessible = GameDefinitionRepository(db).create_private(other, custom())
        db.execute(
            update(GameSessionRow)
            .where(GameSessionRow.id == saved.summary.session_id)
            .values(version_id=inaccessible.version_id)
        )
    with factory() as db, pytest.raises(PersistenceIntegrityError, match="unavailable"):
        GameSessionRepository(db).get(owner, saved.summary.session_id)


def test_active_round_is_highest_round_number(saved_session):
    factory, owner, _, _, saved = saved_session
    sid = saved.summary.session_id
    state = saved.state.reset(rng=Random(77))
    next_id = uuid4()
    with factory.begin() as db:
        # Simulate a future reset command; the repository reads the latest round.
        db.add(
            GameRoundRow(
                id=next_id,
                session_id=sid,
                round_number=2,
                snapshot=dict(serialize_round(state)),
                created_at_us=2,
                updated_at_us=2,
            )
        )
        db.execute(update(GameSessionRow).where(GameSessionRow.id == sid).values(revision=1))
    with factory() as db:
        restored = GameSessionRepository(db).get(owner, sid)
        assert restored.round_id == next_id
        assert restored.round_number == 2
        assert restored.summary.revision == 1
        assert restored.state == state
        assert db.get(GameRoundRow, saved.round_id) is not None
