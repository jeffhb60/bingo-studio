"""Real authenticated library operations and trusted bootstrap across engines."""

from dataclasses import replace
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from bingo_studio.application.game_errors import RecordNotFound
from bingo_studio.application.game_library import GameLibraryService
from bingo_studio.application.ownership import AuthenticationRequired
from bingo_studio.cli import games
from bingo_studio.domain.snapshots import serialize_definition
from bingo_studio.domain.standard import standard_bingo
from bingo_studio.infrastructure.auth.login import AuthenticationService
from bingo_studio.infrastructure.auth.ownership import AuthenticatedGames
from bingo_studio.infrastructure.auth.passwords import Argon2PasswordHasher
from bingo_studio.infrastructure.db.connection import create_session_factory
from bingo_studio.infrastructure.db.game_repository import GameDefinitionRepository
from bingo_studio.infrastructure.db.models import GameDefinitionRow, GameVersionRow
from bingo_studio.infrastructure.db.user_repository import UserRepository

PASSWORD = "Library#TestPassword2026"


def data(name):
    return serialize_definition(replace(standard_bingo(), name=name))


@pytest.fixture
def setup(isolated_database):
    url, engine, _ = isolated_database
    factory = create_session_factory(engine)
    encoded = Argon2PasswordHasher().hash_password(PASSWORD)
    with factory.begin() as db:
        alice = UserRepository(db).create("alice", encoded)
        UserRepository(db).create("bob", encoded)
    auth = AuthenticationService(factory)
    a = auth.login("alice", PASSWORD)
    b = auth.login("bob", PASSWORD)
    assert a is not None and b is not None
    adapter = AuthenticatedGames(factory)
    return url, factory, auth, adapter, GameLibraryService(adapter), alice, a, b


def test_bootstrap_ordering_versions_and_isolation(setup, monkeypatch, capsys):
    url, factory, _, adapter, service, alice, a, b = setup
    assert service.list_games(a.token) == ()
    monkeypatch.setattr(games, "database_url", lambda: url)
    z = service.create_game(a.token, data("zebra"))
    first = service.create_game(a.token, data("alpha"))
    foreign = service.create_game(b.token, data("Bob private"))
    assert games.main(["seed-classic"]) == 0
    output = capsys.readouterr().out
    assert output.startswith("Shared classic ready: ")
    assert games.main(["seed-classic"]) == 0
    assert capsys.readouterr().out == output
    classic, alpha, zebra = service.list_games(a.token)
    assert classic.definition == standard_bingo() and classic.owner_id is None
    assert (alpha, zebra) == (first, z)
    assert service.list_games(b.token) == (classic, foreign)
    assert service.get_game(b.token, classic.version_id) == classic
    assert service.get_game(a.token, first.version_id).owner_id == alice.user_id
    pinned = adapter.create_session(a.token, first.version_id)
    revised = service.revise_game(a.token, first.definition_id, data("New alpha"))
    assert revised.version_number == 2 and revised.version_id != first.version_id
    assert service.get_game(a.token, first.version_id) == first
    assert service.list_games(a.token) == (classic, revised, z)
    assert adapter.get_session(a.token, pinned.summary.session_id).definition == first.definition
    for target in (foreign.version_id, uuid4()):
        with pytest.raises(RecordNotFound, match="Game version not found"):
            service.get_game(a.token, target)
    for target in (foreign.definition_id, classic.definition_id, uuid4()):
        with pytest.raises(RecordNotFound, match="Game definition not found"):
            service.revise_game(a.token, target, data("Attempt"))
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(GameDefinitionRow)) == 4
        assert db.scalar(select(func.count()).select_from(GameVersionRow)) == 5


def test_all_library_calls_reject_revoked_token(setup):
    _, _, auth, _, service, _, a, _ = setup
    first = service.create_game(a.token, data("alpha"))
    auth.logout(a.token)
    for token in (None, a.token):
        with pytest.raises(AuthenticationRequired):
            service.list_games(token)
        with pytest.raises(AuthenticationRequired):
            service.get_game(token, first.version_id)
        with pytest.raises(AuthenticationRequired):
            service.create_game(token, data("Attempt"))
        with pytest.raises(AuthenticationRequired):
            service.revise_game(token, first.definition_id, data("Attempt"))


def test_bootstrap_failure_rolls_back_without_disclosure(isolated_database, monkeypatch, capsys):
    url, engine, _ = isolated_database
    monkeypatch.setattr(games, "database_url", lambda: url)
    original = GameDefinitionRepository.seed_classic

    def fail(self):
        original(self)
        raise SQLAlchemyError("private database information")

    monkeypatch.setattr(GameDefinitionRepository, "seed_classic", fail)
    assert games.main(["seed-classic"]) == 1
    result = capsys.readouterr()
    assert not result.out
    assert "Classic initialization failed" in result.err
    assert "private database information" not in result.err
    with create_session_factory(engine)() as db:
        assert db.scalar(select(func.count()).select_from(GameDefinitionRow)) == 0
        assert db.scalar(select(func.count()).select_from(GameVersionRow)) == 0


def test_bootstrap_cli_rejects_unknown_arguments(monkeypatch, capsys):
    def unexpected(*args):
        pytest.fail("Must not open the database for invalid arguments")

    monkeypatch.setattr(games, "create_database_engine", unexpected)
    with pytest.raises(SystemExit) as exc:
        games.main(["private-argument"])
    assert exc.value.code == 2
    assert "private-argument" not in capsys.readouterr().err
