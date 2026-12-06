"""Real cookie-authenticated gameplay HTTP tests on the portable database harness."""

from dataclasses import replace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from bingo_studio.application.game_errors import ConcurrentWriteConflict
from bingo_studio.domain.snapshots import serialize_definition
from bingo_studio.domain.standard import standard_bingo
from bingo_studio.infrastructure.auth.login import AuthenticationService
from bingo_studio.infrastructure.auth.ownership import AuthenticatedGames
from bingo_studio.infrastructure.auth.passwords import Argon2PasswordHasher
from bingo_studio.infrastructure.db.connection import create_session_factory
from bingo_studio.infrastructure.db.game_repository import GameDefinitionRepository
from bingo_studio.infrastructure.db.user_repository import UserRepository
from bingo_studio.main import create_app
from bingo_studio.web.auth_security import AuthHttpSettings
from bingo_studio.web.game_schemas import MAX_GAME_BODY_BYTES

ORIGIN = "https://bingo.test"
CONFIG = AuthHttpSettings(ORIGIN)
API = "/api/v1"
PASSWORD = "Gameplay#TestPassword2026"


def proof(client):
    response = client.get(API + "/auth/csrf")
    assert response.status_code == 200
    return {"Origin": ORIGIN, "X-CSRF-Token": response.json()["csrf_token"]}


def login(client, username):
    response = client.post(
        API + "/auth/login",
        json={"username": username, "password": PASSWORD},
        headers=proof(client),
    )
    assert response.status_code == 200


def send(client, method, path, data):
    return client.request(method, API + path, json=data, headers=proof(client))


def definition(name="Private game"):
    return serialize_definition(replace(standard_bingo(), name=name))


def start(client, version_id):
    response = send(client, "POST", "/sessions", {"version_id": version_id})
    assert response.status_code == 201
    return response.json()


def command(revision):
    return {"expected_revision": revision, "request_id": str(uuid4())}


@pytest.fixture
def setup(isolated_database, monkeypatch):
    url, engine, _ = isolated_database
    factory = create_session_factory(engine)
    encoded = Argon2PasswordHasher().hash_password(PASSWORD)
    with factory.begin() as db:
        UserRepository(db).create("alice", encoded)
        UserRepository(db).create("bob", encoded)
        classic = GameDefinitionRepository(db).seed_classic()
    auth = AuthenticationService(factory)
    port = AuthenticatedGames(factory)
    # Test normal lifespan wiring too, using a disposable database.
    monkeypatch.setenv("BINGO_DATABASE_URL", url.render_as_string(hide_password=False))
    return auth, port, str(classic.version_id)


def test_complete_http_gameplay(setup):
    _, _, classic = setup
    # Default composition shares the same factory for login and private operations.
    app = create_app(settings=CONFIG)
    with TestClient(app, base_url=ORIGIN) as client:
        login(client, "alice")
        games = client.get(API + "/games")
        assert games.status_code == 200
        assert games.json()[0]["version_id"] == classic
        created = send(client, "POST", "/games", definition())
        assert created.status_code == 201
        version = created.json()
        assert "owner_id" not in version and not version["shared"]
        path = "/games/versions/" + version["version_id"]
        assert client.get(API + path).json() == version
        saved = start(client, version["version_id"])
        assert saved["status"] == "ready" and saved["history"] == []
        assert "owner_id" not in saved["summary"]
        assert "deck" not in saved and "snapshot" not in saved
        session = "/sessions/" + saved["summary"]["session_id"]
        revised = send(
            client,
            "POST",
            "/games/" + version["definition_id"] + "/versions",
            definition("Revised game"),
        )
        assert revised.status_code == 201 and revised.json()["version_number"] == 2
        payload = command(0)
        first = send(client, "POST", session + "/draw", payload)
        assert first.status_code == 200 and first.json()["revision"] == 1
        assert send(client, "POST", session + "/draw", payload).json() == first.json()
        assert send(client, "POST", session + "/draw", command(0)).status_code == 409
        assert send(client, "POST", session + "/reset", payload).status_code == 409
        resumed = client.get(API + session).json()
        assert resumed["definition"] == version["definition"]
        assert resumed["history"] == [first.json()["call"]]
        assert resumed["statistics"]["drawn"] == 1
        assert sum(cell["latest"] for col in resumed["matrix"] for cell in col["cells"]) == 1
        reset = send(client, "POST", session + "/reset", command(1))
        assert reset.status_code == 200 and reset.json()["round_number"] == 2
        assert reset.json()["revision"] == 2
        assert send(client, "POST", session + "/draw", payload).json() == first.json()
        assert client.get(API + session).json()["history"] == []
        assert client.get(API + "/sessions").json()[0]["revision"] == 2
        prefs = client.get(API + "/preferences").json()
        prefs.update(accent="sky", history_limit=0)
        assert send(client, "PUT", "/preferences", prefs).json() == prefs
        assert client.get(API + "/preferences").json() == prefs
        assert send(client, "DELETE", session, {"expected_revision": 1}).status_code == 409
        removed = send(client, "DELETE", session, {"expected_revision": 2})
        assert removed.status_code == 204 and removed.content == b""
        assert client.get(API + session).status_code == 404
        assert client.get(API + "/sessions").json() == []
        assert send(client, "POST", "/auth/logout", {}).status_code == 200
        assert client.get(API + "/games").status_code == 401


def test_isolation_and_atomic_bulk_deletion(setup):
    auth, port, classic = setup
    app = create_app(settings=CONFIG, login_service=auth, game_port=port)
    with TestClient(app, base_url=ORIGIN) as alice, TestClient(app, base_url=ORIGIN) as bob:
        login(alice, "alice")
        login(bob, "bob")
        private = send(alice, "POST", "/games", definition()).json()
        a = start(alice, private["version_id"])["summary"]["session_id"]
        b = start(bob, classic)["summary"]["session_id"]
        assert len(bob.get(API + "/games").json()) == 1
        for resource in ("/games/versions/" + private["version_id"], "/sessions/" + a):
            assert bob.get(API + resource).status_code == 404
        denied = send(bob, "POST", "/sessions", {"version_id": private["version_id"]})
        assert denied.status_code == 404
        assert (
            send(
                bob, "POST", "/games/" + private["definition_id"] + "/versions", definition()
            ).status_code
            == 404
        )
        for action in ("draw", "reset"):
            assert send(bob, "POST", "/sessions/" + a + "/" + action, command(0)).status_code == 404
        assert send(bob, "DELETE", "/sessions/" + a, {"expected_revision": 0}).status_code == 404
        targets = [{"session_id": item, "expected_revision": 0} for item in (b, a)]
        denied = send(bob, "POST", "/sessions/clear-selected", {"targets": targets})
        assert denied.status_code == 404
        assert bob.get(API + "/sessions/" + b).status_code == 200
        cleared = send(bob, "POST", "/sessions/clear-selected", {"targets": targets[:1]})
        assert cleared.json() == {"deleted": 1}
        assert alice.get(API + "/sessions/" + a).status_code == 200
        prefs = alice.get(API + "/preferences").json()
        assert send(alice, "PUT", "/preferences", {**prefs, "accent": "rose"}).status_code == 200
        assert bob.get(API + "/preferences").json() == prefs
        auth.logout(alice.cookies.get(CONFIG.session_cookie))
        assert alice.get(API + "/sessions/" + a).status_code == 401
        assert send(alice, "POST", "/sessions/" + a + "/draw", command(0)).status_code == 401


def test_shared_guard_and_invalid_inputs(setup):
    auth, port, classic = setup
    app = create_app(settings=CONFIG, login_service=auth, game_port=port)
    with TestClient(app, base_url=ORIGIN) as client:
        assert client.get(API + "/games").status_code == 401
        assert client.get(API + "/preferences", headers={"Host": "evil.test"}).status_code == 403
        old = proof(client)
        login(client, "alice")
        url = API + "/sessions"
        data = {"version_id": classic}
        assert client.post(url, json=data, headers=old).status_code == 403
        assert client.post(url, json=data).status_code == 403
        headers = proof(client)
        assert client.post(url, json=data, headers={**headers, "Origin": "null"}).status_code == 403
        repeated = list(headers.items()) + [("X-CSRF-Token", headers["X-CSRF-Token"])]
        assert client.post(url, json=data, headers=repeated).status_code == 403
        spoofed = client.post(url, json={**data, "owner_id": "private-input"}, headers=headers)
        assert spoofed.status_code == 400
        bad = client.post(
            url,
            content=b'{"version_id":"private-input","version_id":"x"}',
            headers={**headers, "Content-Type": "application/json"},
        )
        assert bad.status_code == 400 and "private-input" not in bad.text
        assert bad.headers["cache-control"] == "no-store"
        assert bad.headers["x-content-type-options"] == "nosniff"
        assert client.post(url, content="x", headers=headers).status_code == 415
        compressed = client.post(url, json=data, headers={**headers, "Content-Encoding": "gzip"})
        assert compressed.status_code == 415
        assert client.get(API + "/sessions/private-input").status_code == 400
        assert client.get(API + "/sessions").json() == []
        oversized = client.post(
            url,
            content=b"x" * (MAX_GAME_BODY_BYTES + 1),
            headers={**headers, "Content-Type": "application/json"},
        )
        assert oversized.status_code == 413
        chunks = iter([b"x" * MAX_GAME_BODY_BYTES, b"x"])
        streamed = client.post(
            url, content=chunks, headers={**headers, "Content-Type": "application/json"}
        )
        assert streamed.status_code == 413
        assert client.get(API + "/sessions").json() == []


def test_sanitized_backend_failure_and_contention(setup, monkeypatch):
    auth, port, _ = setup
    app = create_app(settings=CONFIG, login_service=auth, game_port=port)
    with TestClient(app, base_url=ORIGIN) as client:
        login(client, "alice")

        def fail(*args):
            raise RuntimeError("private-data")

        monkeypatch.setattr(port, "list_games", fail)
        result = client.get(API + "/games")
        assert result.status_code == 503 and "private-data" not in result.text

        def contention(*args):
            raise ConcurrentWriteConflict("private-data")

        monkeypatch.setattr(port, "draw", contention)
        result = send(client, "POST", "/sessions/" + str(uuid4()) + "/draw", command(0))
        assert result.status_code == 503 and "private-data" not in result.text


def test_openapi_routes_and_nested_request_schema():
    document = create_app(settings=CONFIG).openapi()
    paths = document["paths"]
    assert (
        sum(
            len(methods)
            for path, methods in paths.items()
            if path.startswith(API) and not path.startswith(API + "/auth")
        )
        == 13
    )
    schema = paths[API + "/games"]["post"]["requestBody"]["content"]["application/json"]["schema"]
    assert schema["properties"]["columns"]["items"]["properties"]["items"]["maxItems"] == 200
    assert paths[API + "/sessions/{session_id}"]["delete"]["responses"]["204"] == {
        "description": "Successful Response"
    }
