"""Transaction, replay and race tests against migrated databases."""

from concurrent.futures import ThreadPoolExecutor
from random import Random
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import event, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bingo_studio.domain.rounds import RoundStatus
from bingo_studio.domain.snapshots import restore_round
from bingo_studio.infrastructure.db.connection import create_session_factory
from bingo_studio.infrastructure.db.game_commands import (
    MAX_REVISION,
    ConcurrentWriteConflict,
    GameCommands,
    RequestConflict,
)
from bingo_studio.infrastructure.db.game_repository import GameDefinitionRepository
from bingo_studio.infrastructure.db.models import CommandReceiptRow, GameRoundRow, GameSessionRow
from bingo_studio.infrastructure.db.repository_errors import (
    PersistenceIntegrityError,
    RecordNotFound,
    RevisionConflict,
)
from bingo_studio.infrastructure.db.session_repository import GameSessionRepository
from bingo_studio.infrastructure.db.user_repository import UserRepository

# Genuine encoded test-only hash; never use the fixture password in production.
TEST_HASH = (
    "$argon2id$v=19$m=19456,t=2,p=1$MDEyMzQ1Njc4OWFiY2RlZg$"
    "G8re6N63CvyDOv7xc7m2vNi3W4nVcq0Wd9bxTMWCLV8"
)


@pytest.fixture
def setup(isolated_database):
    _, engine, _ = isolated_database
    factory = create_session_factory(engine)
    with factory.begin() as db:
        owner = UserRepository(db).create("alice", TEST_HASH).user_id
        other = UserRepository(db).create("bobby", TEST_HASH).user_id
        version = GameDefinitionRepository(db).seed_classic()
        saved = GameSessionRepository(db).create(owner, version.version_id, rng=Random(5))
    return factory, owner, other, saved, engine


def read(factory, owner, session_id):
    with factory() as db:
        return GameSessionRepository(db).get(owner, session_id)


def receipts(factory):
    with factory() as db:
        return db.scalars(select(CommandReceiptRow.request_id)).all()


def test_draw_and_replay_after_later_commands(setup):
    factory, owner, _, saved, _ = setup
    sid = saved.summary.session_id
    commands = GameCommands(factory)
    request = uuid4()
    first = commands.draw(owner, sid, 0, request)
    assert first.call == saved.state.deck.calls[0]
    assert first.statistics.drawn == 1 and first.revision == 1
    second = commands.draw(owner, sid, 1, uuid4())
    assert second.call == saved.state.deck.calls[1]
    assert commands.draw(owner, sid, 0, request) == first
    assert read(factory, owner, sid).state.cursor == 2
    assert len(receipts(factory)) == 2
    with factory() as db:
        row = db.get(CommandReceiptRow, (sid, owner, request))
        assert row.outcome == first.to_data()
        assert set(row.outcome) == {
            "schema_version",
            "command",
            "session_id",
            "round_id",
            "round_number",
            "revision",
            "total",
            "drawn",
            "call",
        }


@pytest.mark.parametrize("mode", ["revision", "command", "stale"])
def test_conflicts_do_not_mutate(setup, mode):
    factory, owner, _, saved, _ = setup
    sid = saved.summary.session_id
    commands = GameCommands(factory)
    request = uuid4()
    commands.draw(owner, sid, 0, request)
    if mode == "revision":
        with pytest.raises(RequestConflict):
            commands.draw(owner, sid, 1, request)
    elif mode == "command":
        with pytest.raises(RequestConflict):
            commands.reset(owner, sid, 0, request)
    else:
        with pytest.raises(RevisionConflict):
            commands.draw(owner, sid, 0, uuid4())
    assert read(factory, owner, sid).state.cursor == 1
    assert len(receipts(factory)) == 1


def test_reset_retains_history_and_replays_exact_outcome(setup):
    factory, owner, _, saved, _ = setup
    sid = saved.summary.session_id
    commands = GameCommands(factory)
    draw_request, reset_request = uuid4(), uuid4()
    drawn = commands.draw(owner, sid, 0, draw_request)
    reset = commands.reset(owner, sid, 1, reset_request, rng=Random(6))
    current = read(factory, owner, sid)
    assert reset.revision == 2 and reset.round_number == 2
    assert reset.round_id != saved.round_id and reset.call is None
    assert current.state == saved.state.reset(rng=Random(6))
    assert current.state.status is RoundStatus.READY
    assert commands.reset(owner, sid, 1, reset_request, rng=Random(7)) == reset
    assert commands.draw(owner, sid, 0, draw_request) == drawn
    with factory() as db:
        prior = db.get(GameRoundRow, saved.round_id)
        assert restore_round(prior.snapshot).cursor == 1
        assert len(db.scalars(select(GameRoundRow.id)).all()) == 2


def test_exhausted_draw_no_op_has_receipt(setup):
    factory, owner, _, saved, _ = setup
    sid = saved.summary.session_id
    with factory.begin() as db:
        state = saved.state
        while state.status is not RoundStatus.EXHAUSTED:
            _, state = state.draw()
        GameSessionRepository(db).save_progress(owner, sid, 0, state)
    commands = GameCommands(factory)
    request = uuid4()
    result = commands.draw(owner, sid, 1, request)
    assert result.call is None and result.revision == 1
    assert result.statistics.remaining == 0
    assert commands.draw(owner, sid, 1, request) == result
    assert read(factory, owner, sid).summary.revision == 1
    assert receipts(factory) == [request]


@pytest.mark.parametrize("operation", ["draw", "reset", "delete", "clear"])
def test_foreign_actor_denied(setup, operation):
    factory, owner, other, saved, _ = setup
    sid = saved.summary.session_id
    commands = GameCommands(factory)
    with pytest.raises(RecordNotFound):
        if operation == "clear":
            commands.clear_selected(other, {sid: 0})
        elif operation == "delete":
            commands.delete(other, sid, 0)
        else:
            getattr(commands, operation)(other, sid, 0, uuid4())
    assert read(factory, owner, sid) == saved
    assert receipts(factory) == []


@pytest.mark.parametrize("revision", [-1, True, 1.2, 2**63])
def test_invalid_revision(setup, revision):
    factory, owner, _, saved, _ = setup
    with pytest.raises(ValueError):
        GameCommands(factory).draw(owner, saved.summary.session_id, revision, uuid4())


@pytest.mark.parametrize("operation", ["draw", "reset"])
def test_rollback_when_receipt_insert_fails(setup, operation):
    factory, owner, _, saved, _ = setup
    sid = saved.summary.session_id
    request = uuid4()
    commands = GameCommands(factory)

    def fail_receipt(db, *_):
        if any(isinstance(row, CommandReceiptRow) for row in db.new):
            raise RuntimeError("injected receipt write failure")

    event.listen(Session, "before_flush", fail_receipt)
    try:
        with pytest.raises(RuntimeError, match="injected"):
            getattr(commands, operation)(owner, sid, 0, request)
    finally:
        event.remove(Session, "before_flush", fail_receipt)
    assert read(factory, owner, sid) == saved
    assert receipts(factory) == []
    with factory() as db:
        assert len(db.scalars(select(GameRoundRow.id)).all()) == 1
    assert getattr(commands, operation)(owner, sid, 0, request).revision == 1


def test_commit_failure_rolls_back(setup):
    factory, owner, _, saved, _ = setup
    sid = saved.summary.session_id

    def fail_commit(_):
        raise RuntimeError("injected commit failure")

    event.listen(Session, "before_commit", fail_commit)
    try:
        with pytest.raises(RuntimeError, match="injected"):
            GameCommands(factory).draw(owner, sid, 0, uuid4())
    finally:
        event.remove(Session, "before_commit", fail_commit)
    assert read(factory, owner, sid) == saved
    assert receipts(factory) == []


@pytest.mark.parametrize("kind", ["digest", "shape", "revision", "call", "version"])
def test_corrupt_receipt_fails_closed(setup, kind):
    factory, owner, _, saved, _ = setup
    sid = saved.summary.session_id
    request = uuid4()
    commands = GameCommands(factory)
    result = commands.draw(owner, sid, 0, request)
    with factory.begin() as db:
        row = db.get(CommandReceiptRow, (sid, owner, request))
        if kind == "digest":
            row.payload_digest = "x" * 64
        else:
            data = result.to_data()
            if kind == "shape":
                data["deck"] = []
            elif kind == "revision":
                data["revision"] = 2
            elif kind == "call":
                data["call"] = {"column": 0, "value": "  private  "}
            else:
                data["schema_version"] = True
            row.outcome = data
    with pytest.raises(PersistenceIntegrityError):
        commands.draw(owner, sid, 0, request)
    assert read(factory, owner, sid).summary.revision == 1


def race(first, second):
    barrier = Barrier(2)

    def run(action):
        barrier.wait(timeout=10)
        try:
            return action()
        except (RevisionConflict, RecordNotFound, RequestConflict) as exc:
            return type(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(run, action) for action in (first, second)]
        return [job.result(timeout=20) for job in jobs]


@pytest.mark.parametrize("same_request", [True, False])
def test_concurrent_draws_same_revision(setup, same_request):
    factory, owner, _, saved, _ = setup
    sid = saved.summary.session_id
    commands = GameCommands(factory)
    first = uuid4()
    second = first if same_request else uuid4()
    results = race(
        lambda: commands.draw(owner, sid, 0, first), lambda: commands.draw(owner, sid, 0, second)
    )
    if same_request:
        assert results[0] == results[1]
    else:
        assert results.count(RevisionConflict) == 1
    assert read(factory, owner, sid).state.cursor == 1
    assert len(receipts(factory)) == 1


def test_concurrent_draw_reset(setup):
    factory, owner, _, saved, _ = setup
    sid = saved.summary.session_id
    commands = GameCommands(factory)
    results = race(
        lambda: commands.draw(owner, sid, 0, uuid4()),
        lambda: commands.reset(owner, sid, 0, uuid4()),
    )
    assert results.count(RevisionConflict) == 1
    current = read(factory, owner, sid)
    assert current.summary.revision == 1
    assert (current.round_number, current.state.cursor) in {(1, 1), (2, 0)}
    assert len(receipts(factory)) == 1


def test_concurrent_draw_delete(setup):
    factory, owner, _, saved, _ = setup
    sid = saved.summary.session_id
    commands = GameCommands(factory)
    results = race(
        lambda: commands.draw(owner, sid, 0, uuid4()), lambda: commands.delete(owner, sid, 0)
    )
    if results[1] is None:
        assert results[0] is RecordNotFound
        assert receipts(factory) == []
    else:
        assert results[1] is RevisionConflict
        assert read(factory, owner, sid).state.cursor == 1
        assert len(receipts(factory)) == 1


def test_clear_selected_rolls_back_if_one_stale(setup):
    factory, owner, other, saved, _ = setup
    sid = saved.summary.session_id
    with factory.begin() as db:
        repo = GameSessionRepository(db)
        second = repo.create(owner, saved.summary.version_id)
        private = repo.create(other, saved.summary.version_id)
        unselected = repo.create(owner, saved.summary.version_id)
    second_id = second.summary.session_id
    commands = GameCommands(factory)
    commands.draw(owner, second_id, 0, uuid4())
    with pytest.raises(RevisionConflict):
        commands.clear_selected(owner, {sid: 0, second_id: 0})
    assert read(factory, owner, sid) == saved
    assert commands.clear_selected(owner, {sid: 0, second_id: 1}) == 2
    with factory() as db:
        assert set(db.scalars(select(GameSessionRow.id)).all()) == {
            private.summary.session_id,
            unselected.summary.session_id,
        }
    assert receipts(factory) == []
    with pytest.raises(RecordNotFound):
        commands.delete(owner, sid, 0)


@pytest.mark.sqlite_only
def test_sqlite_busy_is_retryable_with_same_request(setup):
    factory, owner, _, saved, engine = setup
    sid = saved.summary.session_id
    commands = GameCommands(factory)
    request = uuid4()

    # Set a short busy timeout on newly checked-out connections during this test.
    def short_timeout(connection, *_):
        cursor = connection.cursor()
        try:
            cursor.execute("PRAGMA busy_timeout=25")
        finally:
            cursor.close()

    event.listen(engine, "checkout", short_timeout)
    try:
        with engine.begin() as lock:
            lock.execute(
                update(GameSessionRow)
                .where(GameSessionRow.id == sid)
                .values(revision=GameSessionRow.revision)
            )
            with pytest.raises(ConcurrentWriteConflict):
                commands.draw(owner, sid, 0, request)
    finally:
        event.remove(engine, "checkout", short_timeout)
    assert read(factory, owner, sid) == saved
    assert receipts(factory) == []
    assert commands.draw(owner, sid, 0, request).revision == 1


@pytest.mark.parametrize("operation", ["draw", "reset"])
def test_revision_limit_does_not_overflow(setup, operation):
    factory, owner, _, saved, _ = setup
    sid = saved.summary.session_id
    with factory.begin() as db:
        db.execute(
            update(GameSessionRow).where(GameSessionRow.id == sid).values(revision=MAX_REVISION)
        )
    with pytest.raises(RevisionConflict, match="limit"):
        getattr(GameCommands(factory), operation)(owner, sid, MAX_REVISION, uuid4())
    assert read(factory, owner, sid).state.cursor == 0
    assert read(factory, owner, sid).summary.revision == MAX_REVISION
    assert receipts(factory) == []


@pytest.mark.parametrize("which", ["session", "request"])
def test_invalid_uuid(setup, which):
    factory, owner, _, saved, _ = setup
    sid = saved.summary.session_id
    with pytest.raises(ValueError, match="UUID"):
        GameCommands(factory).draw(
            owner,
            "not-uuid" if which == "session" else sid,
            0,
            "not-uuid" if which == "request" else uuid4(),
        )
    assert receipts(factory) == []


def test_concurrent_reset_replay_creates_only_one_round(setup):
    factory, owner, _, saved, _ = setup
    sid = saved.summary.session_id
    commands = GameCommands(factory)
    request = uuid4()
    results = race(
        lambda: commands.reset(owner, sid, 0, request),
        lambda: commands.reset(owner, sid, 0, request),
    )
    assert results[0] == results[1]
    assert read(factory, owner, sid).round_number == 2
    assert receipts(factory) == [request]
    with factory() as db:
        assert len(db.scalars(select(GameRoundRow.id)).all()) == 2


def test_database_rejected_receipt_rolls_back_actual_writes(setup):
    factory, owner, _, saved, engine = setup
    sid = saved.summary.session_id
    request = uuid4()
    postgres = engine.dialect.name == "postgresql"
    with engine.begin() as conn:
        if postgres:
            conn.execute(
                text("""
                CREATE FUNCTION reject_test_receipt() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN RAISE EXCEPTION 'test receipt rejection' USING ERRCODE = '23514'; END;
                $$
            """)
            )
            conn.execute(
                text("""
                CREATE TRIGGER reject_test_receipt BEFORE INSERT ON command_receipts
                FOR EACH ROW EXECUTE FUNCTION reject_test_receipt()
            """)
            )
        else:
            conn.execute(
                text("""
                CREATE TRIGGER reject_test_receipt BEFORE INSERT ON command_receipts
                BEGIN SELECT RAISE(ABORT, 'test receipt rejection'); END
            """)
            )
    try:
        with pytest.raises(IntegrityError):
            GameCommands(factory).draw(owner, sid, 0, request)
        assert read(factory, owner, sid) == saved
        assert receipts(factory) == []
    finally:
        with engine.begin() as conn:
            if postgres:
                conn.execute(text("DROP TRIGGER reject_test_receipt ON command_receipts"))
                conn.execute(text("DROP FUNCTION reject_test_receipt()"))
            else:
                conn.execute(text("DROP TRIGGER reject_test_receipt"))
    assert GameCommands(factory).draw(owner, sid, 0, request).revision == 1


def test_receipt_valid_shape_but_inconsistent_outcome_rejected(setup):
    factory, owner, _, saved, _ = setup
    sid = saved.summary.session_id
    request = uuid4()
    commands = GameCommands(factory)
    result = commands.reset(owner, sid, 0, request)
    with factory.begin() as db:
        row = db.get(CommandReceiptRow, (sid, owner, request))
        data = result.to_data()
        data["drawn"] = 1
        row.outcome = data
    with pytest.raises(PersistenceIntegrityError):
        commands.reset(owner, sid, 0, request)
    assert read(factory, owner, sid).state.cursor == 0
