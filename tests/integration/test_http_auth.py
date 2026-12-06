"""Real HTTP auth boundary over the migrated SQLite/PostgreSQL test harness."""

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from bingo_studio.infrastructure.auth.login import AuthenticationService
from bingo_studio.infrastructure.auth.passwords import Argon2PasswordHasher
from bingo_studio.infrastructure.db.connection import create_session_factory
from bingo_studio.infrastructure.db.models import LoginSessionRow
from bingo_studio.infrastructure.db.user_repository import UserRepository
from bingo_studio.main import create_app
from bingo_studio.web.auth_security import AuthHttpSettings

ORIGIN = "https://bingo.test"
PREFIX = "/api/v1/auth"
PASSWORD = "Example#Passphrase2026"
REPLACEMENT = "Replacement#Passphrase2026"
CONFIG = AuthHttpSettings(ORIGIN)


@pytest.fixture
def auth_setup(isolated_database):
    _, engine, _ = isolated_database
    factory = create_session_factory(engine)
    with factory.begin() as db:
        account = UserRepository(db).create("alice", Argon2PasswordHasher().hash_password(PASSWORD))
        UserRepository(db).create(
            "disabled", Argon2PasswordHasher().hash_password(PASSWORD), enabled=False
        )
    auth = AuthenticationService(factory)
    app = create_app(settings=CONFIG, login_service=auth)
    with TestClient(app, base_url=ORIGIN) as client:
        yield client, factory, auth, account


def csrf(client):
    response = client.get(PREFIX + "/csrf")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    return {"Origin": ORIGIN, "X-CSRF-Token": response.json()["csrf_token"]}


def login(client, username="alice", password=PASSWORD):
    return client.post(
        PREFIX + "/login", json={"username": username, "password": password}, headers=csrf(client)
    )


def test_login_me_logout_and_cookies(auth_setup):
    client, factory, auth, account = auth_setup
    assert client.get(PREFIX + "/me").status_code == 401
    response = login(client, " Alice ")
    assert response.status_code == 200
    assert response.json() == {"user_id": str(account.user_id), "username": "alice"}
    assert response.headers["cache-control"] == "no-store"
    cookies = response.headers.get_list("set-cookie")
    session_cookie = next(item for item in cookies if item.startswith(CONFIG.session_cookie + "="))
    for flag in ("HttpOnly", "Secure", "SameSite=strict", "Path=/", "Max-Age=43200"):
        assert flag in session_cookie
    assert "Domain=" not in session_cookie
    secret = client.cookies.get(CONFIG.session_cookie)
    assert secret not in response.text
    assert PASSWORD not in response.text
    with factory() as db:
        rows = db.scalars(select(LoginSessionRow)).all()
        assert len(rows) == 1 and rows[0].token_digest != secret
    assert client.get(PREFIX + "/me").json() == response.json()
    assert client.post(PREFIX + "/logout", json={}, headers=csrf(client)).status_code == 200
    assert auth.resolve(secret) is None
    assert client.get(PREFIX + "/me").status_code == 401
    assert client.cookies.get(CONFIG.session_cookie) is None


def test_generic_denial_for_missing_disabled_wrong_password(auth_setup):
    client, factory, _, _ = auth_setup
    results = [
        login(client, name, password)
        for name, password in (
            ("missing", PASSWORD),
            ("disabled", PASSWORD),
            ("alice", "wrong"),
        )
    ]
    assert {response.status_code for response in results} == {401}
    assert len({response.text for response in results}) == 1
    with factory() as db:
        assert not db.scalars(select(LoginSessionRow)).all()


def test_csrf_required_and_bound_to_login(auth_setup):
    client, _, auth, _ = auth_setup
    headers = csrf(client)
    body = {"username": "alice", "password": PASSWORD}
    assert client.post(PREFIX + "/login", json=body).status_code == 403
    for override in (
        {"Origin": "null"},
        {"Origin": "https://evil.test"},
        {"X-CSRF-Token": "0" * 64},
    ):
        response = client.post(PREFIX + "/login", json=body, headers={**headers, **override})
        assert response.status_code == 403
    assert client.post(PREFIX + "/login", json=body, headers=headers).status_code == 200
    secret = client.cookies.get(CONFIG.session_cookie)
    assert client.post(PREFIX + "/logout", json={}, headers=headers).status_code == 403
    assert auth.resolve(secret) is not None
    assert client.get(PREFIX + "/logout").status_code == 405
    assert client.post(PREFIX + "/logout", json={}, headers=csrf(client)).status_code == 200


def test_password_change_revokes_other_sessions(auth_setup):
    client, _, auth, _ = auth_setup
    other = auth.login("alice", PASSWORD)
    assert other is not None
    assert login(client).status_code == 200
    secret = client.cookies.get(CONFIG.session_cookie)
    body = {"current_password": "wrong", "new_password": REPLACEMENT}
    assert client.post(PREFIX + "/password", json=body, headers=csrf(client)).status_code == 401
    body["current_password"] = PASSWORD
    assert client.post(PREFIX + "/password", json=body, headers=csrf(client)).status_code == 200
    assert auth.resolve(secret) is None
    assert auth.resolve(other.token) is None
    assert login(client, password=REPLACEMENT).status_code == 200


@pytest.mark.parametrize(
    "content,status",
    [
        (b"{", 400),
        (b"[]", 400),
        (b'{"username":"alice","password":123}', 400),
        (b'{"username":"alice","password":"x","password":"y"}', 400),
        (b'{"username":"alice","password":"x","owner_id":"fake"}', 400),
        (b"\xff", 400),
        (b"x" * 4097, 413),
        (json.dumps({"username": "a" * 257, "password": PASSWORD}).encode(), 400),
        (json.dumps({"username": "alice", "password": "a" * 129}).encode(), 400),
    ],
)
def test_bad_request_rejected_without_reflection(auth_setup, content, status):
    client, factory, _, _ = auth_setup
    response = client.post(
        PREFIX + "/login",
        content=content,
        headers={**csrf(client), "Content-Type": "application/json"},
    )
    assert response.status_code == status
    assert PASSWORD not in response.text and "fake" not in response.text
    assert response.headers["cache-control"] == "no-store"
    with factory() as db:
        assert not db.scalars(select(LoginSessionRow)).all()


def test_wrong_media_and_encoding(auth_setup):
    client, _, _, _ = auth_setup
    headers = csrf(client)
    response = client.post(PREFIX + "/login", content="username=alice", headers=headers)
    assert response.status_code == 415
    response = client.post(
        PREFIX + "/login", json={}, headers={**headers, "Content-Encoding": "gzip"}
    )
    assert response.status_code == 415


def test_rate_limit_normalizes_username_and_ignores_forwarded_ip(auth_setup):
    client, _, _, _ = auth_setup
    headers = csrf(client)
    for i in range(5):
        response = client.post(
            PREFIX + "/login",
            json={"username": " ALICE ", "password": "wrong"},
            headers={**headers, "X-Forwarded-For": f"192.0.2.{i}"},
        )
        assert response.status_code == 401
    response = client.post(
        PREFIX + "/login", json={"username": "alice", "password": PASSWORD}, headers=headers
    )
    assert response.status_code == 429
    assert response.headers["retry-after"] == "60"


def test_host_and_scheme_rejected(auth_setup):
    client, _, _, _ = auth_setup
    assert client.get(PREFIX + "/csrf", headers={"Host": "evil.test"}).status_code == 403
    assert client.get("http://bingo.test" + PREFIX + "/csrf").status_code == 403


def test_backend_exception_sanitized(auth_setup, monkeypatch):
    client, _, auth, _ = auth_setup

    def fail(*args):
        raise RuntimeError("secret-value-that-must-not-be-reflected")

    monkeypatch.setattr(auth, "login", fail)
    response = login(client)
    assert response.status_code == 503
    assert "secret-value" not in response.text
    assert client.cookies.get(CONFIG.session_cookie) is None


def test_loopback_cookie_opt_in(auth_setup):
    _, _, auth, _ = auth_setup
    config = AuthHttpSettings("http://127.0.0.1:8000", True)
    app = create_app(settings=config, login_service=auth)
    with TestClient(app, base_url=config.origin) as client:
        response = client.get(PREFIX + "/csrf")
        assert response.status_code == 200
        header = response.headers["set-cookie"]
        assert header.startswith(config.csrf_cookie + "=")
        assert "Secure" not in header and "HttpOnly" in header
        response = client.post(
            PREFIX + "/login",
            json={"username": "alice", "password": PASSWORD},
            headers={"Origin": config.origin, "X-CSRF-Token": response.json()["csrf_token"]},
        )
        assert response.status_code == 200
        assert client.get(PREFIX + "/me").status_code == 200


def test_streamed_body_limit(auth_setup):
    client, _, _, _ = auth_setup
    response = client.post(
        PREFIX + "/login",
        content=iter([b"x" * 2048, b"x" * 2048, b"x"]),
        headers={**csrf(client), "Content-Type": "application/json"},
    )
    assert response.status_code == 413


def test_real_application_lifespan(isolated_database, monkeypatch):
    url, engine, _ = isolated_database
    factory = create_session_factory(engine)
    with factory.begin() as db:
        UserRepository(db).create("alice", Argon2PasswordHasher().hash_password(PASSWORD))
    monkeypatch.setenv("BINGO_DATABASE_URL", url.render_as_string(hide_password=False))
    app = create_app(settings=CONFIG)
    with TestClient(app, base_url=ORIGIN) as client:
        assert login(client).status_code == 200
        assert client.get(PREFIX + "/me").json()["username"] == "alice"


def test_password_change_bad_input_and_missing_token(auth_setup):
    client, _, _, _ = auth_setup
    body = {"current_password": PASSWORD, "new_password": REPLACEMENT}
    assert client.post(PREFIX + "/password", json=body, headers=csrf(client)).status_code == 401
    assert login(client).status_code == 200
    body["new_password"] = "short"
    assert client.post(PREFIX + "/password", json=body, headers=csrf(client)).status_code == 400
    assert client.get(PREFIX + "/me").status_code == 200
