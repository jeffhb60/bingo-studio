"""End-to-end Phase 3 acceptance across HTTP, lifecycle and private game access."""

from dataclasses import replace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from bingo_studio.application.account_admin import AccountAdministration
from bingo_studio.application.ownership import AuthenticationRequired
from bingo_studio.cli import accounts
from bingo_studio.domain.standard import standard_bingo
from bingo_studio.infrastructure.auth.login import AuthenticationService
from bingo_studio.infrastructure.auth.ownership import AuthenticatedGames
from bingo_studio.infrastructure.auth.passwords import Argon2PasswordHasher
from bingo_studio.infrastructure.db.account_admin_store import DatabaseAccountAdminStore
from bingo_studio.infrastructure.db.connection import create_session_factory
from bingo_studio.infrastructure.db.models import LoginSessionRow
from bingo_studio.infrastructure.db.repository_errors import RecordNotFound
from bingo_studio.main import create_app
from bingo_studio.web.auth_security import AuthHttpSettings

ORIGIN = "https://bingo.test"
PREFIX = "/api/v1/auth"
PASSWORD = "Bingo#Acceptance2026!"
NEW = "New#Acceptance2026!"
CONFIG = AuthHttpSettings(ORIGIN)


def proof(client):
    response = client.get(PREFIX + "/csrf")
    assert response.status_code == 200
    return {"Origin": ORIGIN, "X-CSRF-Token": response.json()["csrf_token"]}


def login(client, username, password=PASSWORD):
    return client.post(
        PREFIX + "/login", json={"username": username, "password": password}, headers=proof(client)
    )


def test_cli_to_http_to_game_and_revocation(isolated_database, monkeypatch, capsys):
    url, engine, _ = isolated_database
    factory = create_session_factory(engine)
    monkeypatch.setattr(accounts, "database_url", lambda: url)
    monkeypatch.setattr(accounts, "_prompt_password", lambda: PASSWORD)
    assert accounts.main(["create", "alice"]) == 0
    assert accounts.main(["create", "bob"]) == 0
    assert PASSWORD not in capsys.readouterr().out
    auth = AuthenticationService(factory)
    games = AuthenticatedGames(factory)
    app = create_app(settings=CONFIG, login_service=auth)
    with (
        TestClient(app, base_url=ORIGIN) as alice,
        TestClient(app, base_url=ORIGIN) as bob,
    ):
        a = login(alice, "alice")
        b = login(bob, "bob")
        assert a.status_code == b.status_code == 200
        a_token = alice.cookies.get(CONFIG.session_cookie)
        b_token = bob.cookies.get(CONFIG.session_cookie)
        assert a_token != b_token
        private = games.create_game(a_token, replace(standard_bingo(), name="Private"))
        saved = games.create_session(a_token, private.version_id)
        session_id = saved.summary.session_id
        request_id = uuid4()
        drawn = games.draw(a_token, session_id, 0, request_id)
        assert games.draw(a_token, session_id, 0, request_id) == drawn
        with pytest.raises(RecordNotFound):
            games.draw(b_token, session_id, 0, request_id)
        assert accounts.main(["disable", "alice"]) == 0
        assert accounts.main(["enable", "alice"]) == 0
        assert alice.get(PREFIX + "/me").status_code == 401
        with pytest.raises(AuthenticationRequired):
            games.draw(a_token, session_id, 1, uuid4())
        assert bob.get(PREFIX + "/me").status_code == 200
        assert login(alice, "alice").status_code == 200
        fresh = alice.cookies.get(CONFIG.session_cookie)
        restored = games.get_session(fresh, session_id)
        assert restored.summary.revision == 1
        assert restored.history == (drawn.call,)
        assert games.draw(fresh, session_id, 0, request_id) == drawn
        assert alice.post(PREFIX + "/logout", json={}, headers=proof(alice)).status_code == 200
        with pytest.raises(AuthenticationRequired):
            games.get_session(fresh, session_id)
        assert bob.get(PREFIX + "/me").status_code == 200


def test_restart_preserves_login_but_requires_new_csrf(isolated_database):
    _, engine, _ = isolated_database
    factory = create_session_factory(engine)
    admin = AccountAdministration(DatabaseAccountAdminStore(factory), Argon2PasswordHasher())
    admin.create("alice", PASSWORD)
    first_app = create_app(settings=CONFIG, login_service=AuthenticationService(factory))
    with TestClient(first_app, base_url=ORIGIN) as first:
        assert login(first, "alice").status_code == 200
        old_proof = proof(first)
        cookies = dict(first.cookies)
    second_app = create_app(settings=CONFIG, login_service=AuthenticationService(factory))
    with TestClient(second_app, base_url=ORIGIN, cookies=cookies) as second:
        assert second.get(PREFIX + "/me").status_code == 200
        assert second.post(PREFIX + "/logout", json={}, headers=old_proof).status_code == 403
        assert second.get(PREFIX + "/me").status_code == 200
        assert second.post(PREFIX + "/logout", json={}, headers=proof(second)).status_code == 200
        assert second.get(PREFIX + "/me").status_code == 401


@pytest.mark.parametrize("password", ["#" * 15, " 🔑#" + "é" * 125])
def test_password_boundaries_through_cli_and_http(isolated_database, monkeypatch, capsys, password):
    url, engine, _ = isolated_database
    monkeypatch.setattr(accounts, "database_url", lambda: url)
    monkeypatch.setattr(accounts, "_prompt_password", lambda: password)
    assert accounts.main(["create", "alice"]) == 0
    captured = capsys.readouterr()
    assert password not in captured.out and password not in captured.err
    auth = AuthenticationService(create_session_factory(engine))
    with TestClient(create_app(settings=CONFIG, login_service=auth), base_url=ORIGIN) as client:
        assert login(client, "alice", password).status_code == 200
        assert client.get(PREFIX + "/me").json()["username"] == "alice"


@pytest.mark.parametrize("operation", ["logout", "password"])
def test_failed_auth_mutation_keeps_cookie_and_hides_backend_error(
    isolated_database, monkeypatch, operation
):
    _, engine, _ = isolated_database
    factory = create_session_factory(engine)
    admin = AccountAdministration(DatabaseAccountAdminStore(factory), Argon2PasswordHasher())
    admin.create("alice", PASSWORD)
    auth = AuthenticationService(factory)
    with TestClient(create_app(settings=CONFIG, login_service=auth), base_url=ORIGIN) as client:
        assert login(client, "alice").status_code == 200
        token = client.cookies.get(CONFIG.session_cookie)

        def fail(*args):
            raise RuntimeError("secret backend details")

        method = "change_password" if operation == "password" else "logout"
        monkeypatch.setattr(auth, method, fail)
        body = (
            {"current_password": PASSWORD, "new_password": NEW} if operation == "password" else {}
        )
        response = client.post(PREFIX + "/" + operation, json=body, headers=proof(client))
        assert response.status_code == 503
        assert response.headers["cache-control"] == "no-store"
        assert "secret backend details" not in response.text
        assert "set-cookie" not in response.headers
        assert client.cookies.get(CONFIG.session_cookie) == token
        assert client.get(PREFIX + "/me").status_code == 200


def test_duplicate_security_headers_rejected(isolated_database):
    _, engine, _ = isolated_database
    factory = create_session_factory(engine)
    admin = AccountAdministration(DatabaseAccountAdminStore(factory), Argon2PasswordHasher())
    admin.create("alice", PASSWORD)
    auth = AuthenticationService(factory)
    with TestClient(create_app(settings=CONFIG, login_service=auth), base_url=ORIGIN) as client:
        response = client.get(
            PREFIX + "/csrf", headers=[("Host", "bingo.test"), ("Host", "evil.test")]
        )
        assert response.status_code == 403
        headers = list(proof(client).items())
        body = {"username": "alice", "password": PASSWORD}
        for extra in (
            ("Origin", ORIGIN),
            ("X-CSRF-Token", "0" * 64),
            ("X-CSRF-Token", headers[1][1]),
        ):
            response = client.post(PREFIX + "/login", json=body, headers=[*headers, extra])
            assert response.status_code == 403
        with factory() as db:
            assert not db.scalars(select(LoginSessionRow)).all()
        assert client.post(PREFIX + "/login", json=body, headers=dict(headers)).status_code == 200
