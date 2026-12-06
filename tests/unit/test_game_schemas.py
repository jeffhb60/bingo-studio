"""Typed gameplay transport contracts, before any network route is exposed."""

import json
from dataclasses import replace
from random import Random
from uuid import uuid4

import pytest
from pydantic import ValidationError

from bingo_studio.application.game_contracts import (
    MAX_REVISION,
    CommandOutcome,
    GameVersion,
    SessionSummary,
    SessionView,
)
from bingo_studio.application.game_library import validate_definition
from bingo_studio.application.preferences import validate_preferences
from bingo_studio.domain.accounts import Preferences
from bingo_studio.domain.games import GameValidationError
from bingo_studio.domain.matrix import build_call_matrix
from bingo_studio.domain.rounds import Round
from bingo_studio.domain.standard import standard_bingo
from bingo_studio.web.game_schemas import (
    MAX_COLUMN_ITEMS,
    MAX_DELETE_TARGETS,
    MAX_GAME_BODY_BYTES,
    ClearSelectedRequest,
    ClearSelectedResponse,
    CommandRequest,
    CommandResponse,
    CreateSessionRequest,
    DefinitionRequest,
    DeleteSessionRequest,
    GameVersionResponse,
    PreferencesRequest,
    PreferencesResponse,
    RequestSchemaError,
    RequestTooLarge,
    SessionResponse,
    SessionSummaryResponse,
    parse_request,
)


def body(data):
    return json.dumps(data).encode("utf-8")


def definition_data():
    return {
        "name": "  Test night  ",
        "word": "aAbCd",
        "columns": [{"letter": letter, "items": [1, " two "]} for letter in "aAbCd"],
    }


def test_definition_request_preserves_domain_normalization():
    parsed = parse_request(body(definition_data()), DefinitionRequest)
    assert parsed.columns[0].items == [1, " two "]
    result = validate_definition(parsed.model_dump())
    assert result.name == "Test night"
    assert result.word == "AABCD"
    assert result.columns[0].items == ("1", "two")
    assert result.free_center is True


@pytest.mark.parametrize(
    "change",
    [
        {"name": " "},
        {"name": "a" * 129},
        {"name": "secret\x00"},
        {"name": "\ud800"},
        {"word": "ABCDEE"},
        {"word": "ÅBCDE"},
        {"columns": []},
        {"free_center": 1},
        {"owner_id": "private-secret"},
        {"version_id": "private-secret"},
    ],
)
def test_invalid_definition_fields(change):
    with pytest.raises(RequestSchemaError, match="^Invalid request\\.$") as exc:
        parse_request(body({**definition_data(), **change}), DefinitionRequest)
    assert "private-secret" not in str(exc.value)
    assert exc.value.__suppress_context__


@pytest.mark.parametrize(
    "column",
    [
        {"letter": "A", "items": []},
        {"letter": "A", "items": list(range(MAX_COLUMN_ITEMS + 1))},
        {"letter": "A", "items": [True]},
        {"letter": "A", "items": [1.0]},
        {"letter": "A", "items": [2**63]},
        {"letter": "A", "items": [-(2**63) - 1]},
        {"letter": "A", "items": ["a" * 129]},
        {"letter": "A", "items": ["\x00"]},
        {"letter": "A", "items": ["\ud800"]},
        {"letter": "A", "items": [" "]},
        {"letter": "A", "items": [None]},
        {"letter": "A", "items": ["x"], "deck": []},
        {"letter": "AB", "items": ["x"]},
    ],
)
def test_invalid_nested_column(column):
    data = definition_data()
    data["columns"][0] = column
    with pytest.raises(RequestSchemaError):
        parse_request(body(data), DefinitionRequest)


def test_domain_still_enforces_heading_and_duplicate_invariants():
    for column in ({"letter": "Z", "items": [1]}, {"letter": "A", "items": [1, "1"]}):
        data = definition_data()
        data["columns"][0] = column
        parsed = parse_request(body(data), DefinitionRequest)
        with pytest.raises(GameValidationError, match="Invalid game definition"):
            validate_definition(parsed.model_dump())


def test_definition_boundaries():
    data = definition_data()
    data["name"] = "x" * 128
    data["columns"][0]["items"] = [-(2**63), MAX_REVISION, "x" * 128, *range(197)]
    parsed = parse_request(body(data), DefinitionRequest)
    assert len(parsed.columns[0].items) == MAX_COLUMN_ITEMS
    assert len(validate_definition(parsed.model_dump()).name) == 128


@pytest.mark.parametrize("revision", [-1, MAX_REVISION + 1, True, 1.0, "1", None])
def test_revision_rejects_coercion_and_out_of_range(revision):
    with pytest.raises(RequestSchemaError):
        parse_request(
            body({"expected_revision": revision, "request_id": str(uuid4())}), CommandRequest
        )
    with pytest.raises(RequestSchemaError):
        parse_request(body({"expected_revision": revision}), DeleteSessionRequest)


@pytest.mark.parametrize("identifier", ["not-a-uuid", "0" * 32, 1, None, str(uuid4()).upper()])
def test_uuid_requires_canonical_json_string(identifier):
    with pytest.raises(RequestSchemaError):
        parse_request(body({"version_id": identifier}), CreateSessionRequest)


def test_valid_identifiers_and_revision_bounds():
    version, request = uuid4(), uuid4()
    parsed_version = parse_request(body({"version_id": str(version)}), CreateSessionRequest)
    assert parsed_version.version_id == version
    for revision in (0, MAX_REVISION):
        parsed = parse_request(
            body({"expected_revision": revision, "request_id": str(request)}), CommandRequest
        )
        assert parsed.expected_revision == revision and parsed.request_id == request
        deletion = parse_request(body({"expected_revision": revision}), DeleteSessionRequest)
        assert deletion.expected_revision == revision


def test_bulk_selection_is_explicit_bounded_and_unique():
    targets = [
        {"session_id": str(uuid4()), "expected_revision": i} for i in range(MAX_DELETE_TARGETS)
    ]
    parsed = parse_request(body({"targets": targets}), ClearSelectedRequest)
    expected = {t.session_id: t.expected_revision for t in parsed.targets}
    assert parsed.expected_revisions() == expected
    assert parse_request(b'{"targets":[]}', ClearSelectedRequest).expected_revisions() == {}
    oversized = [*targets, {"session_id": str(uuid4()), "expected_revision": 0}]
    for bad in ([targets[0], targets[0]], oversized):
        with pytest.raises(RequestSchemaError):
            parse_request(body({"targets": bad}), ClearSelectedRequest)
    assert ClearSelectedResponse(deleted=2).model_dump(mode="json") == {"deleted": 2}


@pytest.mark.parametrize(
    "change",
    [
        {"site_title": "x" * 61},
        {"tagline": "x" * 141},
        {"tagline": " "},
        {"accent": "invalid"},
        {"history_limit": True},
        {"history_limit": -1},
        {"history_limit": 51},
        {"owner_id": "private"},
    ],
)
def test_preference_strict_fields(change):
    original = PreferencesResponse.from_preferences(Preferences()).model_dump()
    with pytest.raises(RequestSchemaError):
        parse_request(body({**original, **change}), PreferencesRequest)


def test_preference_request_and_response():
    for limit in (0, 50):
        parsed = parse_request(
            body(
                {
                    "site_title": " Test ",
                    "tagline": "A test",
                    "accent": "sky",
                    "history_limit": limit,
                }
            ),
            PreferencesRequest,
        )
        result = validate_preferences(parsed.model_dump())
        response = PreferencesResponse.from_preferences(result)
        assert response.model_dump(mode="json") == {
            "site_title": "Test",
            "tagline": "A test",
            "accent": "sky",
            "history_limit": limit,
        }
    with pytest.raises(RequestSchemaError):
        parse_request(b'{"site_title":"only one field"}', PreferencesRequest)


@pytest.mark.parametrize(
    "raw",
    [
        b"{",
        b"[]",
        b"\xff",
        b'{"expected_revision":0,"expected_revision":1}',
        b'{"expected_revision":NaN}',
        b'{"expected_revision":Infinity}',
        b'{"expected_revision":-Infinity}',
        b'{"x":{"secret":"a","secret":"b"}}',
        b"[" * 2000 + b"]" * 2000,
        b'{"expected_revision":' + b"9" * 5000 + b"}",
    ],
)
def test_malformed_json_is_sanitized(raw):
    with pytest.raises(RequestSchemaError, match="^Invalid request\\.$"):
        parse_request(raw, DeleteSessionRequest)


def test_body_limit_checked_before_decode():
    valid = b'{"expected_revision":0}'
    padded = valid + b" " * (MAX_GAME_BODY_BYTES - len(valid))
    assert parse_request(padded, DeleteSessionRequest).expected_revision == 0
    with pytest.raises(RequestTooLarge, match="^Request too large\\.$"):
        parse_request(padded + b" ", DeleteSessionRequest)


def test_game_projection_excludes_owner_and_internal_shared_key():
    game = GameVersion(uuid4(), uuid4(), 1, uuid4(), None, standard_bingo(), 123)
    response = GameVersionResponse.from_version(game)
    payload = response.model_dump(mode="json")
    assert set(payload) == {
        "definition_id",
        "version_id",
        "version_number",
        "shared",
        "definition",
        "created_at_us",
    }
    assert payload["shared"] is False
    assert str(game.owner_id) not in response.model_dump_json()
    shared = replace(game, owner_id=None, shared_key="classic-bingo")
    assert GameVersionResponse.from_version(shared).shared
    assert len(payload["definition"]["columns"]) == 5
    with pytest.raises(ValidationError):
        response.shared = True


def test_session_projection_has_only_drawn_history_and_definition_order_matrix():
    initial = Round.start(standard_bingo(), rng=Random(7))
    _, state = initial.draw()
    _, state = state.draw()
    summary = SessionSummary(uuid4(), uuid4(), uuid4(), 2, 100, 200)
    view = SessionView(
        summary,
        uuid4(),
        1,
        state.definition,
        state.status,
        state.statistics,
        state.history,
        state.current,
        state.previous,
        build_call_matrix(state),
    )
    response = SessionResponse.from_view(view)
    data = response.model_dump(mode="json")
    assert set(data) == {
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
    assert data["summary"] == SessionSummaryResponse.from_summary(summary).model_dump(mode="json")
    assert "owner_id" not in data["summary"]
    assert str(summary.owner_id) not in response.model_dump_json()
    assert len(data["history"]) == 2
    assert data["current"] == data["history"][-1]
    assert data["previous"] == data["history"][-2]
    assert data["statistics"]["remaining"] == 73
    assert data["status"] == "active"
    first_column = [cell["call"]["value"] for cell in data["matrix"][0]["cells"]]
    assert first_column == [str(i) for i in range(1, 16)]
    cells = [cell for column in data["matrix"] for cell in column["cells"]]
    assert sum(cell["drawn"] for cell in cells) == 2
    assert sum(cell["latest"] for cell in cells) == 1
    assert not {"deck", "cursor", "snapshot"} & set(data)


def test_command_projection_preserves_historical_outcome_and_null_call():
    state = Round.start(standard_bingo(), rng=Random(7))
    call, drawn = state.draw()
    outcome = CommandOutcome("draw", uuid4(), uuid4(), 1, 1, drawn.statistics, call)
    response = CommandResponse.from_outcome(outcome)
    assert response.model_dump(mode="json")["call"] == outcome.to_data()["call"]
    assert response.revision == 1
    reset = CommandOutcome("reset", outcome.session_id, uuid4(), 2, 2, state.statistics, None)
    assert CommandResponse.from_outcome(reset).model_dump(mode="json")["call"] is None


def test_json_schema_declares_strict_shape_and_limits():
    schema = DefinitionRequest.model_json_schema()
    assert schema["additionalProperties"] is False
    assert schema["properties"]["columns"]["maxItems"] == 5
    assert schema["$defs"]["ColumnRequest"]["properties"]["items"]["maxItems"] == MAX_COLUMN_ITEMS
    assert CommandRequest.model_json_schema()["properties"]["request_id"]["format"] == "uuid"
