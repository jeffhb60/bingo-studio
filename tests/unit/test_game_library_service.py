"""Transport-independent validation and delegation tests."""

from copy import deepcopy
from uuid import uuid4

import pytest

from bingo_studio.application.game_library import GameLibraryService, validate_definition
from bingo_studio.domain.games import GameValidationError


def definition_data():
    return {
        "name": "  My private game  ",
        "word": "aaaaa",
        "columns": [{"letter": "a", "items": [1, "  Café  "]} for _ in range(5)],
    }


def test_normalization_and_detachment():
    data = definition_data()
    result = validate_definition(data)
    assert result.name == "My private game"
    assert result.word == "AAAAA"
    assert result.columns[0].items == ("1", "Café")
    assert result.free_center is True
    data["columns"][0]["items"].clear()
    assert result.total_calls == 10


@pytest.mark.parametrize(
    "change",
    [
        {"owner_id": "spoofed"},
        {"version_number": 1},
        {"name": "  "},
        {"name": "\x00private"},
        {"name": "\ud800"},
        {"word": "ABCDE"},
        {"free_center": 1},
        {"columns": None},
        {"columns": []},
        {"columns": [{"letter": "a", "items": ["private", "PRIVATE"]}] * 5},
        {"columns": [{"letter": "a", "items": [True]}] * 5},
        {"columns": [{"letter": "a", "items": ["\ud800"]}] * 5},
        {"columns": [{"letter": "a", "items": ["\x00"]}] * 5},
        {"columns": [{"letter": "a", "items": [1], "owner_id": "spoofed"}] * 5},
    ],
)
def test_invalid_data_never_echoes_private_content(change):
    with pytest.raises(GameValidationError, match="^Invalid game definition\\.$"):
        validate_definition({**definition_data(), **deepcopy(change)})


def test_non_object_rejected():
    with pytest.raises(GameValidationError):
        validate_definition([])


def test_service_delegates_single_mutation_with_token():
    identifier = uuid4()
    result = object()
    calls = []

    class Port:
        def get_game(self, token, version_id):
            calls.append((token, version_id))
            return result

        def create_game(self, token, definition):
            calls.append((token, definition))
            return result

        def revise_game(self, token, definition_id, definition):
            calls.append((token, definition_id, definition))
            return result

    service = GameLibraryService(Port())
    data = definition_data()
    assert service.create_game("opaque", data) is result
    assert service.revise_game("opaque", identifier, data) is result
    expected = validate_definition(data)
    assert calls == [("opaque", expected), ("opaque", identifier, expected)]
    with pytest.raises(GameValidationError):
        service.create_game("opaque", {})
    with pytest.raises(GameValidationError):
        service.revise_game("opaque", "not-a-uuid", data)
    with pytest.raises(GameValidationError):
        service.get_game("opaque", "not-a-uuid")
    assert len(calls) == 2
