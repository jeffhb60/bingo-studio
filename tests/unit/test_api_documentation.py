"""Documentation describes the actual security, validation and response contracts."""

import json

import pytest

from bingo_studio.main import create_app
from bingo_studio.web.api_errors import ErrorResponse, error_response
from bingo_studio.web.auth_security import AuthHttpSettings
from bingo_studio.web.game_schemas import (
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
    SessionResponse,
    SessionSummaryResponse,
    parse_request,
)

API = "/api/v1"


@pytest.fixture
def document():
    return create_app(settings=AuthHttpSettings("https://bingo.test")).openapi()


def test_all_operations_and_security(document):
    operations = [
        (path, method, operation)
        for path, methods in document["paths"].items()
        if path.startswith(API + "/")
        for method, operation in methods.items()
    ]
    assert len(operations) == 18
    assert len({op["operationId"] for _, _, op in operations}) == 18
    for path, method, operation in operations:
        assert operation["description"]
        anonymous = path in {API + "/auth/" + name for name in ("csrf", "login", "logout")}
        assert operation["security"] == ([] if anonymous else [{"BrowserSession": []}])
        headers = [p for p in operation.get("parameters", []) if p["in"] == "header"]
        if method != "get":
            assert len(headers) == 1
            assert headers[0]["name"] == "X-CSRF-Token" and headers[0]["required"]
            assert "example" in operation["requestBody"]["content"]["application/json"]
        else:
            assert headers == [] and "requestBody" not in operation
        assert "422" not in operation["responses"]
        assert {"403", "500"} <= operation["responses"].keys()
    scheme = document["components"]["securitySchemes"]["BrowserSession"]
    assert scheme["name"] == "__Host-bingo_session" and scheme["in"] == "cookie"
    assert "security" not in document["paths"]["/health"]["get"]


def test_schema_refs_resolve_and_errors_match_runtime(document):
    def visit(value):
        if isinstance(value, dict):
            if "$ref" in value:
                ref = value["$ref"]
                assert ref.startswith("#/")
                target = document
                for part in ref[2:].split("/"):
                    target = target[part]
                assert isinstance(target, dict)
            for item in value.values():
                visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)

    visit(document)
    for path, methods in document["paths"].items():
        if not path.startswith(API + "/"):
            continue
        for operation in methods.values():
            for status, response in operation["responses"].items():
                if int(status) < 400:
                    continue
                media = response["content"]["application/json"]
                assert media["schema"] == {"$ref": "#/components/schemas/ErrorResponse"}
                for code, example in media["examples"].items():
                    error = ErrorResponse.model_validate(example["value"])
                    actual = error_response(error.error.code)
                    assert error.error.code == code
                    assert actual.status_code == int(status)
                    assert json.loads(actual.body) == example["value"]
    draw = document["paths"][API + "/sessions/{session_id}/draw"]["post"]["responses"]
    assert set(draw["409"]["content"]["application/json"]["examples"]) == {
        "revision_conflict",
        "request_conflict",
    }
    assert set(draw["503"]["content"]["application/json"]["examples"]) == {
        "database_contention",
        "service_unavailable",
    }
    assert "Retry-After" in draw["503"]["headers"]
    login = document["paths"][API + "/auth/login"]["post"]["responses"]
    assert "Retry-After" in login["429"]["headers"]
    assert "429" not in draw


@pytest.mark.parametrize(
    "method,path,schema",
    [
        ("post", "/games", DefinitionRequest),
        ("post", "/games/{definition_id}/versions", DefinitionRequest),
        ("post", "/sessions", CreateSessionRequest),
        ("post", "/sessions/{session_id}/draw", CommandRequest),
        ("post", "/sessions/{session_id}/reset", CommandRequest),
        ("delete", "/sessions/{session_id}", DeleteSessionRequest),
        ("post", "/sessions/clear-selected", ClearSelectedRequest),
        ("put", "/preferences", PreferencesRequest),
    ],
)
def test_request_examples_validate(document, method, path, schema):
    operation = document["paths"][API + path][method]
    example = operation["requestBody"]["content"]["application/json"]["example"]
    assert isinstance(parse_request(json.dumps(example).encode(), schema), schema)


@pytest.mark.parametrize(
    "method,path,status,schema,is_list",
    [
        ("get", "/games", "200", GameVersionResponse, True),
        ("post", "/games", "201", GameVersionResponse, False),
        ("get", "/games/versions/{version_id}", "200", GameVersionResponse, False),
        ("post", "/games/{definition_id}/versions", "201", GameVersionResponse, False),
        ("get", "/sessions", "200", SessionSummaryResponse, True),
        ("post", "/sessions", "201", SessionResponse, False),
        ("get", "/sessions/{session_id}", "200", SessionResponse, False),
        ("post", "/sessions/{session_id}/draw", "200", CommandResponse, False),
        ("post", "/sessions/{session_id}/reset", "200", CommandResponse, False),
        ("post", "/sessions/clear-selected", "200", ClearSelectedResponse, False),
        ("get", "/preferences", "200", PreferencesResponse, False),
        ("put", "/preferences", "200", PreferencesResponse, False),
    ],
)
def test_response_examples_validate(document, method, path, status, schema, is_list):
    operation = document["paths"][API + path][method]
    example = operation["responses"][status]["content"]["application/json"]["example"]
    for item in example if is_list else [example]:
        assert isinstance(schema.model_validate_json(json.dumps(item)), schema)
    delete = document["paths"][API + "/sessions/{session_id}"]["delete"]["responses"]
    assert "content" not in delete["204"]


def test_documents_are_cached_per_app_and_independent():
    first = create_app(settings=AuthHttpSettings("https://bingo.test"))
    second = create_app(settings=AuthHttpSettings("http://127.0.0.1:8000", True))
    doc = first.openapi()
    assert first.openapi() is doc
    doc["paths"][API + "/games"]["post"]["requestBody"]["content"]["application/json"]["example"][
        "name"
    ] = "mutated"
    other = second.openapi()
    assert other is not doc
    assert other["components"]["securitySchemes"]["BrowserSession"]["name"] == "bingo_dev_session"
    assert (
        other["paths"][API + "/games"]["post"]["requestBody"]["content"]["application/json"][
            "example"
        ]["name"]
        != "mutated"
    )
