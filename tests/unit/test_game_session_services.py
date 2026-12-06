"""Application validation, ordering and exact delegation without infrastructure."""

from dataclasses import asdict
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest

from bingo_studio.application.game_contracts import MAX_REVISION, SessionSummary
from bingo_studio.application.game_errors import RevisionConflict
from bingo_studio.application.game_ports import GameSessionPort, PreferencePort
from bingo_studio.application.game_sessions import GameSessionService
from bingo_studio.application.preferences import PreferenceService, validate_preferences
from bingo_studio.domain.accounts import Preferences
from bingo_studio.domain.games import GameValidationError


def test_session_delegation_preserves_results_and_request_identity():
    port = Mock(spec=GameSessionPort)
    service = GameSessionService(port)
    token, identifier, request = "opaque", uuid4(), uuid4()
    for name in ("create_session", "get_session"):
        assert getattr(service, name)(token, identifier) is getattr(port, name).return_value
        getattr(port, name).assert_called_once_with(token, identifier)
    for name in ("draw", "reset"):
        assert (
            getattr(service, name)(token, identifier, MAX_REVISION, request)
            is getattr(port, name).return_value
        )
        getattr(port, name).assert_called_once_with(token, identifier, MAX_REVISION, request)
    assert service.delete(token, identifier, 0) is None
    port.delete.assert_called_once_with(token, identifier, 0)
    selection = {identifier: 4}
    assert service.clear_selected(token, selection) is port.clear_selected.return_value
    port.clear_selected.assert_called_once_with(token, selection)
    assert port.clear_selected.call_args.args[1] is not selection
    port.reset_mock()
    service.clear_selected(None, {})
    port.clear_selected.assert_called_once_with(None, {})


def test_session_listing_order():
    port = Mock(spec=GameSessionPort)
    owner, version = uuid4(), uuid4()
    first = SessionSummary(UUID(int=1), owner, version, 0, 0, 5)
    second = SessionSummary(UUID(int=2), owner, version, 0, 0, 5)
    third = SessionSummary(UUID(int=3), owner, version, 0, 0, 9)
    port.list_sessions.return_value = (second, first, third)
    assert GameSessionService(port).list_sessions("opaque") == (third, first, second)
    port.list_sessions.assert_called_once_with("opaque")


@pytest.mark.parametrize("revision", [-1, MAX_REVISION + 1, True, 1.0, "1", None])
def test_invalid_revision_never_reaches_port(revision):
    port = Mock(spec=GameSessionPort)
    service = GameSessionService(port)
    sid, request = uuid4(), uuid4()
    for name in ("draw", "reset"):
        with pytest.raises(GameValidationError, match="Invalid expected revision"):
            getattr(service, name)("opaque", sid, revision, request)
    with pytest.raises(GameValidationError):
        service.delete("opaque", sid, revision)
    with pytest.raises(GameValidationError):
        service.clear_selected("opaque", {sid: revision})
    assert port.mock_calls == []


def test_invalid_identifiers_and_selection_never_reach_port():
    port = Mock(spec=GameSessionPort)
    service = GameSessionService(port)
    sid, request = uuid4(), uuid4()
    for name in ("create_session", "get_session"):
        with pytest.raises(GameValidationError):
            getattr(service, name)("opaque", "private")
    for name in ("draw", "reset"):
        with pytest.raises(GameValidationError):
            getattr(service, name)("opaque", "private", 0, request)
        with pytest.raises(GameValidationError):
            getattr(service, name)("opaque", sid, 0, "private")
    with pytest.raises(GameValidationError):
        service.delete("opaque", "private", 0)
    for selection in ([], {"private": 0}, {sid: 0, "private": 1}):
        with pytest.raises(GameValidationError):
            service.clear_selected("opaque", selection)
    assert port.mock_calls == []


def test_conflict_is_not_retried_or_replaced():
    port = Mock(spec=GameSessionPort)
    conflict = RevisionConflict("Session revision changed.")
    port.draw.side_effect = conflict
    sid, request = uuid4(), uuid4()
    with pytest.raises(RevisionConflict) as exc:
        GameSessionService(port).draw("opaque", sid, 0, request)
    assert exc.value is conflict
    port.draw.assert_called_once_with("opaque", sid, 0, request)
    assert len(port.mock_calls) == 1


@pytest.mark.parametrize("limit", [0, 50])
def test_preferences_normalization_and_exact_delegation(limit):
    data = {
        "site_title": "  Café  ",
        "tagline": "  Game night  ",
        "accent": "sky",
        "history_limit": limit,
    }
    expected = Preferences("Café", "Game night", "sky", limit)
    port = Mock(spec=PreferencePort)
    service = PreferenceService(port)
    port.replace_preferences.return_value = expected
    assert validate_preferences(data) == expected
    assert service.get_preferences("opaque") is port.get_preferences.return_value
    assert service.replace_preferences("opaque", data) == expected
    port.get_preferences.assert_called_once_with("opaque")
    port.replace_preferences.assert_called_once_with("opaque", expected)


@pytest.mark.parametrize(
    "change",
    [
        {"owner_id": "private"},
        {"site_title": " "},
        {"site_title": "x" * 61},
        {"tagline": "x" * 141},
        {"tagline": "\ud800"},
        {"site_title": "\x00private"},
        {"accent": "private"},
        {"accent": 1},
        {"history_limit": True},
        {"history_limit": -1},
        {"history_limit": 51},
        {"history_limit": "5"},
        {"site_title": 42},
        {"tagline": None},
    ],
)
def test_invalid_preferences_are_sanitized_without_port_calls(change):
    port = Mock(spec=PreferencePort)
    with pytest.raises(GameValidationError, match=r"^Invalid preferences\.$"):
        PreferenceService(port).replace_preferences("opaque", {**asdict(Preferences()), **change})
    assert port.mock_calls == []


def test_preferences_require_complete_object():
    for data in ({}, [], {"site_title": "Bingo"}):
        with pytest.raises(GameValidationError):
            validate_preferences(data)
