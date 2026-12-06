"""Application ports are transport-neutral and retain stable result/error identities."""

import inspect
import subprocess
import sys
from dataclasses import FrozenInstanceError, fields
from uuid import uuid4

import pytest

from bingo_studio.application import game_contracts, game_errors
from bingo_studio.application.game_contracts import CommandOutcome, SessionView
from bingo_studio.application.game_ports import (
    AuthenticatedGamePort,
    GameLibraryPort,
    GameSessionPort,
    PreferencePort,
)
from bingo_studio.domain.games import Call
from bingo_studio.domain.rounds import RoundStatistics
from bingo_studio.infrastructure.auth.ownership import AuthenticatedGames
from bingo_studio.infrastructure.db import game_commands, game_repository, repository_errors
from bingo_studio.infrastructure.db.session_repository import SessionSummary


def test_ports_import_without_transport_or_database():
    script = """
import sys
from bingo_studio.application import game_contracts, game_errors, game_ports
assert not any(
    name == 'sqlalchemy' or name.startswith(('sqlalchemy.', 'fastapi', 'starlette',
                                             'bingo_studio.infrastructure', 'bingo_studio.web'))
    for name in sys.modules
)
"""
    subprocess.run([sys.executable, "-c", script], check=True)


@pytest.mark.parametrize(
    "port, names",
    [
        (GameLibraryPort, {"list_games", "get_game", "create_game", "revise_game"}),
        (
            GameSessionPort,
            {
                "create_session",
                "get_session",
                "list_sessions",
                "draw",
                "reset",
                "delete",
                "clear_selected",
            },
        ),
        (PreferencePort, {"get_preferences", "replace_preferences"}),
    ],
)
def test_adapter_implements_each_token_bound_port(port, names):
    assert port.__abstractmethods__ == names
    assert AuthenticatedGamePort in AuthenticatedGames.__mro__
    assert not AuthenticatedGames.__abstractmethods__
    for name in names:
        expected = inspect.signature(getattr(port, name))
        actual = inspect.signature(getattr(AuthenticatedGames, name))
        assert expected == actual
        assert tuple(actual.parameters)[:2] == ("self", "token")
        assert "owner_id" not in actual.parameters


def test_existing_result_and_error_imports_are_aliases():
    assert game_repository.GameVersion is game_contracts.GameVersion
    assert SessionSummary is game_contracts.SessionSummary
    assert game_commands.CommandOutcome is CommandOutcome
    assert game_commands.RequestConflict is game_errors.RequestConflict
    assert game_commands.ConcurrentWriteConflict is game_errors.ConcurrentWriteConflict
    for name in (
        "RepositoryError",
        "RecordNotFound",
        "PersistenceIntegrityError",
        "RevisionConflict",
    ):
        assert getattr(repository_errors, name) is getattr(game_errors, name)
    assert issubclass(game_errors.RequestConflict, game_errors.RepositoryError)


def test_safe_result_shape_and_receipt_compatibility():
    assert {item.name for item in fields(SessionView)} == {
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
    session_id, round_id = uuid4(), uuid4()
    outcome = CommandOutcome(
        "draw", session_id, round_id, 1, 1, RoundStatistics(75, 1), Call(0, "1")
    )
    assert outcome.to_data() == {
        "schema_version": 1,
        "command": "draw",
        "session_id": str(session_id),
        "round_id": str(round_id),
        "round_number": 1,
        "revision": 1,
        "total": 75,
        "drawn": 1,
        "call": {"column": 0, "value": "1"},
    }
    with pytest.raises(FrozenInstanceError):
        outcome.revision = 2
