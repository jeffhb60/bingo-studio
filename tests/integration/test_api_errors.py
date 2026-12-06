"""HTTP error contracts: stable codes, safe messages and preserved state."""

from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from bingo_studio.application.game_errors import (
    ConcurrentWriteConflict,
    PersistenceIntegrityError,
    RecordNotFound,
    RequestConflict,
    RevisionConflict,
)
from bingo_studio.application.ownership import AuthenticationRequired
from bingo_studio.domain.games import GameValidationError
from bingo_studio.infrastructure.auth.login import AuthenticationService
from bingo_studio.infrastructure.auth.ownership import AuthenticatedGames
from bingo_studio.infrastructure.auth.passwords import Argon2PasswordHasher
from bingo_studio.infrastructure.db.connection import create_session_factory
from bingo_studio.infrastructure.db.game_repository import GameDefinitionRepository
from bingo_studio.infrastructure.db.user_repository import UserRepository
from bingo_studio.main import create_app
from bingo_studio.web.auth_security import AuthHttpSettings

ORIGIN = "https://bingo.test"
API = "/api/v1"
PRIVATE = "private-marker-do-not-reflect"


def assert_error(response, status, code):
    assert response.status_code == status
    data = response.json()
    assert set(data) == {"error"}
    assert set(data["error"]) == {"code", "message"}
    assert data["error"]["code"] == code
    assert data["error"]["message"]
    assert PRIVATE not in response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    return data


@pytest.fixture
def setup():
    auth, port = Mock(), Mock()
    auth.login.return_value = None
    auth.resolve.return_value = None
    app = create_app(settings=AuthHttpSettings(ORIGIN), login_service=auth, game_port=port)
    return app, auth, port


def proof(client):
    response = client.get(API + "/auth/csrf")
    assert response.status_code == 200
    return {"Origin": ORIGIN, "X-CSRF-Token": response.json()["csrf_token"]}


@pytest.mark.parametrize(
    "failure,status,code,retry",
    [
        (AuthenticationRequired, 401, "authentication_required", None),
        (RecordNotFound, 404, "resource_not_found", None),
        (RevisionConflict, 409, "revision_conflict", None),
        (RequestConflict, 409, "request_conflict", None),
        (ConcurrentWriteConflict, 503, "database_contention", "1"),
        (GameValidationError, 400, "invalid_request", None),
        (PersistenceIntegrityError, 503, "service_unavailable", None),
        (RuntimeError, 503, "service_unavailable", None),
        (ValueError, 503, "service_unavailable", None),
    ],
)
def test_known_and_unknown_service_errors(setup, failure, status, code, retry):
    app, _, port = setup
    port.draw.side_effect = failure(PRIVATE)
    with TestClient(app, base_url=ORIGIN) as client:
        response = client.post(
            API + "/sessions/" + str(uuid4()) + "/draw",
            json={"expected_revision": 0, "request_id": str(uuid4())},
            headers=proof(client),
        )
        assert_error(response, status, code)
        assert response.headers.get("retry-after") == retry
        # No implicit refresh, second read or automatic retry.
        port.draw.assert_called_once()
        port.get_session.assert_not_called()


def test_shared_authentication_and_throttle_envelope(setup):
    app, auth, port = setup
    port.list_games.side_effect = AuthenticationRequired(PRIVATE)
    with TestClient(app, base_url=ORIGIN) as client:
        me = assert_error(client.get(API + "/auth/me"), 401, "authentication_required")
        assert assert_error(client.get(API + "/games"), 401, "authentication_required") == me
        headers = proof(client)
        for _ in range(5):
            response = client.post(
                API + "/auth/login",
                json={"username": "alice", "password": PRIVATE},
                headers=headers,
            )
            assert assert_error(response, 401, "authentication_required") == me
        response = client.post(
            API + "/auth/login",
            json={"username": "ALICE", "password": PRIVATE},
            headers=headers,
        )
        assert_error(response, 429, "rate_limited")
        assert response.headers["retry-after"] == "60"
        assert auth.login.call_count == 5


def test_shared_request_and_csrf_errors(setup):
    app, _, port = setup
    with TestClient(app, base_url=ORIGIN) as client:
        headers = proof(client)
        assert_error(
            client.get(API + "/games", headers={"Host": "evil.test"}), 403, "origin_denied"
        )
        for path in ("/sessions", "/auth/login"):
            assert_error(client.post(API + path, json={}), 403, "csrf_failed")
            assert_error(
                client.post(API + path, content=PRIVATE, headers=headers),
                415,
                "unsupported_media_type",
            )
            assert_error(
                client.post(API + path, json={"extra": PRIVATE}, headers=headers),
                400,
                "invalid_request",
            )
            assert_error(
                client.post(
                    API + path,
                    content=b"x" * (256 * 1024 + 1),
                    headers={**headers, "Content-Type": "application/json"},
                ),
                413,
                "request_too_large",
            )
        port.create_session.assert_not_called()


def test_framework_errors_and_non_api_compatibility(setup):
    app, _, _ = setup

    @app.get(API + "/test-validation")
    def validate(value: int):
        return value

    @app.get(API + "/test-exception")
    def unexpected():
        raise RuntimeError(PRIVATE)

    @app.get(API + "/test-http-exception")
    def unexpected_http():
        raise HTTPException(418, detail=PRIVATE, headers={"X-Private": PRIVATE})

    @app.get("/test-validation")
    def non_api_validation(value: int):
        return value

    with TestClient(app, base_url=ORIGIN) as client:
        assert_error(client.get(API + "/missing"), 404, "resource_not_found")
        assert_error(client.get(API), 404, "resource_not_found")
        response = client.post(API + "/auth/me")
        assert_error(response, 405, "method_not_allowed")
        assert response.headers["allow"] == "GET"
        assert_error(client.get(API + "/test-validation?value=" + PRIVATE), 400, "invalid_request")
        assert_error(client.get(API + "/test-exception"), 500, "internal_error")
        response = client.get(API + "/test-http-exception")
        assert_error(response, 418, "http_error")
        assert "x-private" not in response.headers
        assert client.get("/health").json() == {"status": "ok"}
        assert client.post("/health").json() == {"detail": "Method Not Allowed"}
        assert client.get("/test-validation?value=bad").status_code == 422


def test_backend_failure_does_not_clear_cookie_or_suggest_retry(setup):
    app, auth, _ = setup
    auth.logout.side_effect = RuntimeError(PRIVATE)
    with TestClient(app, base_url=ORIGIN) as client:
        client.cookies.set("__Host-bingo_session", "a" * 43)
        response = client.post(API + "/auth/logout", json={}, headers=proof(client))
        assert_error(response, 503, "service_unavailable")
        assert "retry-after" not in response.headers
        assert "set-cookie" not in response.headers
        assert client.cookies.get("__Host-bingo_session") == "a" * 43
        auth.logout.assert_called_once()


def test_real_database_conflict_privacy_and_replay(isolated_database):
    _, engine, _ = isolated_database
    factory = create_session_factory(engine)
    password = "Disposable#Acceptance2026"
    encoded = Argon2PasswordHasher().hash_password(password)
    with factory.begin() as db:
        UserRepository(db).create("alice", encoded)
        UserRepository(db).create("bob", encoded)
        version = GameDefinitionRepository(db).seed_classic()
    auth = AuthenticationService(factory)
    app = create_app(
        settings=AuthHttpSettings(ORIGIN),
        login_service=auth,
        game_port=AuthenticatedGames(factory),
    )
    with TestClient(app, base_url=ORIGIN) as alice, TestClient(app, base_url=ORIGIN) as bob:
        for client, username in ((alice, "alice"), (bob, "bob")):
            response = client.post(
                API + "/auth/login",
                json={"username": username, "password": password},
                headers=proof(client),
            )
            assert response.status_code == 200
        headers = proof(alice)
        created = alice.post(
            API + "/sessions", json={"version_id": str(version.version_id)}, headers=headers
        )
        assert created.status_code == 201
        path = API + "/sessions/" + created.json()["summary"]["session_id"]
        missing = assert_error(
            bob.get(API + "/sessions/" + str(uuid4())), 404, "resource_not_found"
        )
        assert assert_error(bob.get(path), 404, "resource_not_found") == missing
        payload = {"expected_revision": 0, "request_id": str(uuid4())}
        first = alice.post(path + "/draw", json=payload, headers=headers)
        assert first.status_code == 200
        stale = {**payload, "request_id": str(uuid4())}
        assert_error(
            alice.post(path + "/draw", json=stale, headers=headers), 409, "revision_conflict"
        )
        assert_error(
            alice.post(path + "/reset", json=payload, headers=headers), 409, "request_conflict"
        )
        assert alice.post(path + "/draw", json=payload, headers=headers).json() == first.json()
        view = alice.get(path).json()
        assert view["summary"]["revision"] == 1
        assert view["history"] == [first.json()["call"]]
        auth.logout(alice.cookies.get("__Host-bingo_session"))
        assert_error(alice.get(path), 401, "authentication_required")
