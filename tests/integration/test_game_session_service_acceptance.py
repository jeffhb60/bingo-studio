"""Application session and preference use cases over the portable DB harness."""

from dataclasses import asdict
from uuid import uuid4

import pytest

from bingo_studio.application.game_errors import RecordNotFound, RequestConflict, RevisionConflict
from bingo_studio.application.game_sessions import GameSessionService
from bingo_studio.application.ownership import AuthenticationRequired
from bingo_studio.application.preferences import PreferenceService
from bingo_studio.domain.accounts import Preferences
from bingo_studio.domain.games import GameDefinition
from bingo_studio.domain.rounds import RoundStatus
from bingo_studio.infrastructure.auth.login import AuthenticationService
from bingo_studio.infrastructure.auth.ownership import AuthenticatedGames
from bingo_studio.infrastructure.auth.passwords import Argon2PasswordHasher
from bingo_studio.infrastructure.db.connection import create_session_factory
from bingo_studio.infrastructure.db.game_repository import GameDefinitionRepository
from bingo_studio.infrastructure.db.user_repository import UserRepository

PASSWORD = "Session#TestPassword2026"


@pytest.fixture
def setup(isolated_database):
    _, engine, _ = isolated_database
    factory = create_session_factory(engine)
    encoded = Argon2PasswordHasher().hash_password(PASSWORD)
    with factory.begin() as db:
        alice = UserRepository(db).create("alice", encoded)
        UserRepository(db).create("bob", encoded)
        classic = GameDefinitionRepository(db).seed_classic()
        small = GameDefinition.from_data(
            {
                "name": "Small",
                "word": "AAAAA",
                "columns": [{"letter": "A", "items": ["same"]} for _ in range(5)],
            }
        )
        private = GameDefinitionRepository(db).create_private(alice.user_id, small)
    auth = AuthenticationService(factory)
    a, b = auth.login("alice", PASSWORD), auth.login("bob", PASSWORD)
    assert a is not None and b is not None
    adapter = AuthenticatedGames(factory)
    return (
        factory,
        auth,
        GameSessionService(adapter),
        PreferenceService(adapter),
        a,
        b,
        classic,
        private,
    )


def test_draw_exhaustion_resume_reset_and_historical_replay(setup):
    factory, _, sessions, _, a, _, _, private = setup
    initial = sessions.create_session(a.token, private.version_id)
    sid = initial.summary.session_id
    assert initial.status == RoundStatus.READY
    request = uuid4()
    first = sessions.draw(a.token, sid, 0, request)
    resumed = GameSessionService(AuthenticatedGames(factory))
    assert resumed.get_session(a.token, sid).history == (first.call,)
    for revision in range(1, 5):
        resumed.draw(a.token, sid, revision, uuid4())
    exhausted = resumed.get_session(a.token, sid)
    assert exhausted.status == RoundStatus.EXHAUSTED
    assert len(set(exhausted.history)) == 5
    assert all(cell.drawn for column in exhausted.matrix for cell in column.cells)
    assert sum(cell.latest for column in exhausted.matrix for cell in column.cells) == 1
    assert exhausted.current == exhausted.history[-1]
    assert exhausted.previous == exhausted.history[-2]
    empty_request = uuid4()
    no_call = resumed.draw(a.token, sid, 5, empty_request)
    assert no_call.call is None and no_call.revision == 5
    assert resumed.draw(a.token, sid, 5, empty_request) == no_call
    assert resumed.draw(a.token, sid, 0, request) == first
    with pytest.raises(RequestConflict):
        resumed.reset(a.token, sid, 0, request)
    with pytest.raises(RevisionConflict):
        resumed.draw(a.token, sid, 0, uuid4())
    reset_request = uuid4()
    reset = resumed.reset(a.token, sid, 5, reset_request)
    assert resumed.reset(a.token, sid, 5, reset_request) == reset
    current = resumed.get_session(a.token, sid)
    assert current.history == () and current.status == RoundStatus.READY
    assert current.round_id != initial.round_id and current.round_number == 2
    assert current.summary.version_id == private.version_id and current.summary.revision == 6
    assert resumed.draw(a.token, sid, 0, request) == first
    assert not {"deck", "snapshot", "state", "token"} & set(asdict(current))
    resumed.delete(a.token, sid, 6)
    with pytest.raises(RecordNotFound):
        resumed.draw(a.token, sid, 0, request)


def test_owner_isolation_and_confirmed_bulk_delete(setup):
    _, auth, sessions, _, a, b, classic, private = setup
    with pytest.raises(RecordNotFound):
        sessions.create_session(b.token, private.version_id)
    first = sessions.create_session(a.token, classic.version_id).summary.session_id
    second = sessions.create_session(a.token, classic.version_id).summary.session_id
    foreign = sessions.create_session(b.token, classic.version_id).summary.session_id
    for target in (foreign, uuid4()):
        with pytest.raises(RecordNotFound):
            sessions.get_session(a.token, target)
        with pytest.raises(RecordNotFound):
            sessions.draw(a.token, target, 0, uuid4())
        with pytest.raises(RecordNotFound):
            sessions.reset(a.token, target, 0, uuid4())
        with pytest.raises(RecordNotFound):
            sessions.delete(a.token, target, 0)
    with pytest.raises(RecordNotFound):
        sessions.clear_selected(a.token, {first: 0, foreign: 0})
    assert {x.session_id for x in sessions.list_sessions(a.token)} == {first, second}
    sessions.draw(a.token, second, 0, uuid4())
    with pytest.raises(RevisionConflict):
        sessions.clear_selected(a.token, {first: 0, second: 0})
    assert {x.session_id for x in sessions.list_sessions(a.token)} == {first, second}
    new = sessions.create_session(a.token, classic.version_id).summary.session_id
    assert sessions.clear_selected(a.token, {first: 0, second: 1}) == 2
    assert [x.session_id for x in sessions.list_sessions(a.token)] == [new]
    assert [x.session_id for x in sessions.list_sessions(b.token)] == [foreign]
    auth.logout(a.token)
    with pytest.raises(AuthenticationRequired):
        sessions.clear_selected(a.token, {})


def test_preferences_are_private_persistent_and_do_not_truncate_history(setup):
    factory, auth, sessions, preferences, a, b, classic, _ = setup
    view = sessions.create_session(a.token, classic.version_id)
    sid = view.summary.session_id
    sessions.draw(a.token, sid, 0, uuid4())
    replacement = Preferences("Café", "Our game night", "violet", 0)
    assert preferences.replace_preferences(a.token, asdict(replacement)) == replacement
    assert preferences.get_preferences(b.token) == Preferences()
    resumed = PreferenceService(AuthenticatedGames(factory))
    assert resumed.get_preferences(a.token) == replacement
    assert len(sessions.get_session(a.token, sid).history) == 1
    auth.logout(a.token)
    with pytest.raises(AuthenticationRequired):
        resumed.get_preferences(a.token)
    with pytest.raises(AuthenticationRequired):
        resumed.replace_preferences(a.token, asdict(Preferences()))
    new = auth.login("alice", PASSWORD)
    assert new is not None and resumed.get_preferences(new.token) == replacement
