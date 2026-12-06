"""Authenticated private operations on the same migrated SQLite/PostgreSQL harness."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from threading import Event
from uuid import uuid4

import pytest
from sqlalchemy import event, update

from bingo_studio.application.account_admin import AccountAdministration
from bingo_studio.application.ownership import AuthenticationRequired
from bingo_studio.domain.accounts import Preferences
from bingo_studio.domain.standard import standard_bingo
from bingo_studio.infrastructure.auth import ownership
from bingo_studio.infrastructure.auth.login import AuthenticationService
from bingo_studio.infrastructure.auth.ownership import AuthenticatedGames
from bingo_studio.infrastructure.auth.passwords import Argon2PasswordHasher
from bingo_studio.infrastructure.db.account_admin_store import DatabaseAccountAdminStore
from bingo_studio.infrastructure.db.connection import create_session_factory
from bingo_studio.infrastructure.db.game_repository import GameDefinitionRepository
from bingo_studio.infrastructure.db.models import UserRow
from bingo_studio.infrastructure.db.repository_errors import RecordNotFound, RevisionConflict
from bingo_studio.infrastructure.db.session_repository import GameSessionRepository
from bingo_studio.infrastructure.db.user_repository import UserRepository

PASSWORD = "Bingo#TestPassword2026"
DEFINITION = replace(standard_bingo(), name="Private test game")


@pytest.fixture(scope="module")
def hasher():
    return Argon2PasswordHasher()


@pytest.fixture(scope="module")
def password_hash(hasher):
    return hasher.hash_password(PASSWORD)


@pytest.fixture
def setup(isolated_database, hasher, password_hash):
    _, engine, _ = isolated_database
    factory = create_session_factory(engine)
    with factory.begin() as db:
        alice = UserRepository(db).create("alice", password_hash)
        bob = UserRepository(db).create("bob", password_hash)
        classic = GameDefinitionRepository(db).seed_classic()
    clock = [1_000_000]
    auth = AuthenticationService(factory, hasher=hasher, clock=lambda: clock[0])
    games = AuthenticatedGames(factory, clock=lambda: clock[0])
    admin = AccountAdministration(DatabaseAccountAdminStore(factory), hasher)
    a = auth.login("alice", PASSWORD)
    b = auth.login("bob", PASSWORD)
    assert a is not None and b is not None
    return factory, engine, clock, auth, games, admin, alice, bob, classic, a, b


def test_owner_library_and_shared_read_only(setup):
    _, _, _, _, games, _, alice, bob, classic, a, b = setup
    first = games.create_game(a.token, DEFINITION)
    second = games.create_game(b.token, DEFINITION)
    assert first.owner_id == alice.user_id and second.owner_id == bob.user_id
    assert {g.version_id for g in games.list_games(a.token)} == {
        classic.version_id,
        first.version_id,
    }
    assert {g.version_id for g in games.list_games(b.token)} == {
        classic.version_id,
        second.version_id,
    }
    assert games.get_game(b.token, classic.version_id) == classic
    revised = games.revise_game(a.token, first.definition_id, replace(DEFINITION, name="Revised"))
    assert revised.version_number == 2
    assert games.get_game(a.token, first.version_id) == first
    for target in (first.definition_id, classic.definition_id):
        with pytest.raises(RecordNotFound):
            games.revise_game(b.token, target, DEFINITION)
    with pytest.raises(RecordNotFound):
        games.get_game(b.token, first.version_id)
    with pytest.raises(RecordNotFound):
        games.create_session(b.token, first.version_id)


def test_session_projection_and_commands(setup):
    factory, _, _, _, games, _, alice, _, classic, a, b = setup
    view = games.create_session(a.token, classic.version_id)
    sid = view.summary.session_id
    assert view.summary.owner_id == alice.user_id and view.history == ()
    assert set(asdict(view)) == {
        "summary",
        "round_id",
        "round_number",
        "definition",
        "status",
        "statistics",
        "history",
        "current",
        "previous",
        "matrix",
    }
    assert view.current is None and view.previous is None
    request = uuid4()
    outcome = games.draw(a.token, sid, 0, request)
    assert games.draw(a.token, sid, 0, request) == outcome
    view = games.get_session(a.token, sid)
    assert view.history == (outcome.call,) and view.current == outcome.call
    with factory() as db:
        state = GameSessionRepository(db).get(alice.user_id, sid).state
        assert view.history == state.history
    assert sum(cell.drawn for col in view.matrix for cell in col.cells) == 1
    assert games.list_sessions(b.token) == ()
    assert games.list_sessions(a.token) == (view.summary,)
    with pytest.raises(RevisionConflict):
        games.draw(a.token, sid, 0, uuid4())
    reset = games.reset(a.token, sid, 1, uuid4())
    assert reset.round_number == 2 and reset.revision == 2
    assert games.get_session(a.token, sid).history == ()
    games.delete(a.token, sid, 2)
    assert games.list_sessions(a.token) == ()


def test_cross_owner_sessions_and_receipts_denied(setup):
    _, _, _, _, games, _, _, _, classic, a, b = setup
    target = games.create_session(a.token, classic.version_id).summary.session_id
    own = games.create_session(b.token, classic.version_id).summary.session_id
    request = uuid4()
    games.draw(a.token, target, 0, request)
    for attempt in (
        lambda: games.get_session(b.token, target),
        lambda: games.draw(b.token, target, 0, request),
        lambda: games.reset(b.token, target, 1, uuid4()),
        lambda: games.delete(b.token, target, 1),
        lambda: games.clear_selected(b.token, {own: 0, target: 1}),
    ):
        with pytest.raises(RecordNotFound, match="Game session not found"):
            attempt()
    assert games.get_session(a.token, target).summary.revision == 1
    assert games.get_session(b.token, own).summary.revision == 0
    assert games.clear_selected(b.token, {own: 0}) == 1
    assert games.get_session(a.token, target).summary.revision == 1


def test_preferences_scope(setup):
    _, _, _, _, games, _, _, _, _, a, b = setup
    updated = Preferences(site_title="Alice's Bingo", accent="rose")
    assert games.replace_preferences(a.token, updated) == updated
    assert games.get_preferences(a.token) == updated
    assert games.get_preferences(b.token) == Preferences()


@pytest.mark.parametrize(
    "kind", ["missing", "malformed", "unknown", "logout", "expiry", "disable", "reset"]
)
def test_all_private_operations_require_live_token(setup, kind):
    _, _, clock, auth, games, admin, _, _, classic, a, b = setup
    sid = games.create_session(a.token, classic.version_id).summary.session_id
    private = games.create_game(a.token, DEFINITION)
    token = a.token
    if kind == "missing":
        token = None
    elif kind == "malformed":
        token = "not-a-token"
    elif kind == "unknown":
        token = "A" * 43
    elif kind == "logout":
        auth.logout(token)
    elif kind == "expiry":
        clock[0] = a.expires_at_us
    elif kind == "disable":
        admin.set_enabled("alice", False)
        admin.set_enabled("alice", True)
    else:
        admin.reset_password("alice", "Another#testPassword2026")
    for attempt in (
        lambda: games.list_games(token),
        lambda: games.get_game(token, private.version_id),
        lambda: games.create_game(token, DEFINITION),
        lambda: games.revise_game(token, private.definition_id, DEFINITION),
        lambda: games.create_session(token, classic.version_id),
        lambda: games.get_session(token, sid),
        lambda: games.list_sessions(token),
        lambda: games.draw(token, sid, 0, uuid4()),
        lambda: games.reset(token, sid, 0, uuid4()),
        lambda: games.delete(token, sid, 0),
        lambda: games.clear_selected(token, {}),
        lambda: games.get_preferences(token),
        lambda: games.replace_preferences(token, Preferences()),
    ):
        with pytest.raises(AuthenticationRequired, match="Authentication required"):
            attempt()
    if kind != "expiry":
        assert games.list_sessions(b.token) == ()


def test_corrupt_identity_fails_closed(setup):
    factory, _, _, _, games, _, alice, _, _, a, _ = setup
    with factory.begin() as db:
        db.execute(update(UserRow).where(UserRow.id == alice.user_id).values(username="ALICE"))
    with pytest.raises(AuthenticationRequired):
        games.list_games(a.token)
    with factory.begin() as db:
        db.execute(update(UserRow).where(UserRow.id == alice.user_id).values(username_key="ALICE"))
    with pytest.raises(AuthenticationRequired):
        games.list_games(a.token)


def test_expiry_rechecked_after_token_lock(setup):
    _, engine, clock, _, games, _, _, _, classic, a, _ = setup
    sid = games.create_session(a.token, classic.version_id).summary.session_id

    def advance_clock(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("UPDATE login_sessions"):
            clock[0] = a.expires_at_us

    event.listen(engine, "after_cursor_execute", advance_clock)
    try:
        with pytest.raises(AuthenticationRequired):
            games.draw(a.token, sid, 0, uuid4())
    finally:
        event.remove(engine, "after_cursor_execute", advance_clock)
    clock[0] = 1_000_000
    assert games.get_session(a.token, sid).summary.revision == 0


def test_authorized_draw_then_revocation(setup, monkeypatch):
    _, engine, _, auth, games, _, _, _, classic, a, _ = setup
    sid = games.create_session(a.token, classic.version_id).summary.session_id
    authorized, release, logout_started = Event(), Event(), Event()
    real_authorize = ownership._authorize

    def hold(db, token, clock):
        result = real_authorize(db, token, clock)
        authorized.set()
        assert release.wait(5)
        return result

    def observe_logout(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("DELETE FROM login_sessions"):
            logout_started.set()

    monkeypatch.setattr(ownership, "_authorize", hold)
    event.listen(engine, "before_cursor_execute", observe_logout)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            draw = pool.submit(games.draw, a.token, sid, 0, uuid4())
            try:
                assert authorized.wait(5)
                logout = pool.submit(auth.logout, a.token)
                assert logout_started.wait(5)
            finally:
                release.set()
            assert draw.result(timeout=10).revision == 1
            logout.result(timeout=10)
    finally:
        event.remove(engine, "before_cursor_execute", observe_logout)
    assert auth.resolve(a.token) is None
    with pytest.raises(AuthenticationRequired):
        games.get_session(a.token, sid)
    fresh = auth.login("alice", PASSWORD)
    assert fresh is not None
    assert games.get_session(fresh.token, sid).summary.revision == 1


def test_logout_first_blocks_draw(setup):
    _, engine, _, auth, games, _, _, _, classic, a, _ = setup
    sid = games.create_session(a.token, classic.version_id).summary.session_id
    deleted, release, attempted = Event(), Event(), Event()

    def after_delete(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("DELETE FROM login_sessions"):
            deleted.set()
            assert release.wait(5)

    def before_authorize(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("UPDATE users"):
            attempted.set()

    event.listen(engine, "after_cursor_execute", after_delete)
    event.listen(engine, "before_cursor_execute", before_authorize)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            logout = pool.submit(auth.logout, a.token)
            try:
                assert deleted.wait(5)
                draw = pool.submit(games.draw, a.token, sid, 0, uuid4())
                assert attempted.wait(5)
            finally:
                release.set()
            logout.result(timeout=10)
            with pytest.raises(AuthenticationRequired):
                draw.result(timeout=10)
    finally:
        event.remove(engine, "after_cursor_execute", after_delete)
        event.remove(engine, "before_cursor_execute", before_authorize)
    fresh = auth.login("alice", PASSWORD)
    assert fresh is not None
    assert games.get_session(fresh.token, sid).summary.revision == 0


def test_disable_first_blocks_draw(setup):
    _, engine, _, auth, games, admin, _, _, classic, a, _ = setup
    sid = games.create_session(a.token, classic.version_id).summary.session_id
    deleted, release, attempted = Event(), Event(), Event()

    def after_delete(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("DELETE FROM login_sessions"):
            deleted.set()
            assert release.wait(5)

    def before_authorize(conn, cursor, statement, parameters, context, executemany):
        # The authenticated account UPDATE includes a session digest subquery.
        if statement.startswith("UPDATE users") and "SELECT login_sessions" in statement:
            attempted.set()

    event.listen(engine, "after_cursor_execute", after_delete)
    event.listen(engine, "before_cursor_execute", before_authorize)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            disable = pool.submit(admin.set_enabled, "alice", False)
            try:
                assert deleted.wait(5)
                draw = pool.submit(games.draw, a.token, sid, 0, uuid4())
                assert attempted.wait(5)
            finally:
                release.set()
            assert not disable.result(timeout=10).enabled
            with pytest.raises(AuthenticationRequired):
                draw.result(timeout=10)
    finally:
        event.remove(engine, "after_cursor_execute", after_delete)
        event.remove(engine, "before_cursor_execute", before_authorize)
    assert admin.set_enabled("alice", True).enabled
    assert auth.resolve(a.token) is None
    fresh = auth.login("alice", PASSWORD)
    assert fresh is not None
    assert games.get_session(fresh.token, sid).summary.revision == 0


def test_disabled_account_with_stale_token_denied(setup):
    factory, _, _, _, games, _, alice, _, _, a, _ = setup
    # Simulate inconsistent external DB administration; bypass the normal revoke path.
    with factory.begin() as db:
        db.execute(update(UserRow).where(UserRow.id == alice.user_id).values(enabled=False))
    with pytest.raises(AuthenticationRequired):
        games.list_games(a.token)
