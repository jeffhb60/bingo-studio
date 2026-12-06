"""Release-gate HTTP workflows on real migrated SQLite or PostgreSQL databases."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from bingo_studio.infrastructure.auth.passwords import Argon2PasswordHasher
from bingo_studio.infrastructure.db.connection import create_session_factory
from bingo_studio.infrastructure.db.game_repository import GameDefinitionRepository
from bingo_studio.infrastructure.db.models import CommandReceiptRow
from bingo_studio.infrastructure.db.session_repository import GameSessionRepository
from bingo_studio.infrastructure.db.user_repository import UserRepository
from bingo_studio.main import create_app
from bingo_studio.web.auth_security import AuthHttpSettings

API = "/api/v1"
HTTPS = AuthHttpSettings("https://bingo.test")
LOOPBACK = AuthHttpSettings("http://127.0.0.1:8000", True)
PASSWORD = "Release#TestPassword2026"
NEW_PASSWORD = "Changed#TestPassword2026"


@pytest.fixture
def prepared(isolated_database, monkeypatch):
    url, engine, _ = isolated_database
    factory = create_session_factory(engine)
    encoded = Argon2PasswordHasher().hash_password(PASSWORD)
    with factory.begin() as db:
        alice = UserRepository(db).create("alice", encoded)
        UserRepository(db).create("bob", encoded)
        classic = GameDefinitionRepository(db).seed_classic()
    monkeypatch.setenv("BINGO_DATABASE_URL", url.render_as_string(hide_password=False))
    return factory, alice.user_id, str(classic.version_id)


def proof(client, config):
    response = client.get(API + "/auth/csrf")
    assert response.status_code == 200
    return {"Origin": config.origin, "X-CSRF-Token": response.json()["csrf_token"]}


def login(client, config, username="alice", password=PASSWORD):
    return client.post(
        API + "/auth/login",
        json={"username": username, "password": password},
        headers=proof(client, config),
    )


def start(client, config, version):
    response = client.post(
        API + "/sessions", json={"version_id": version}, headers=proof(client, config)
    )
    assert response.status_code == 201
    return response.json()["summary"]["session_id"]


def command(revision):
    return {"expected_revision": revision, "request_id": str(uuid4())}


@pytest.mark.parametrize("config", [HTTPS, LOOPBACK], ids=["https", "local-http"])
def test_restart_preserves_login_deck_and_receipt(prepared, config):
    factory, owner, version = prepared
    with TestClient(create_app(settings=config), base_url=config.origin) as client:
        assert login(client, config).status_code == 200
        sid = start(client, config, version)
        path = API + "/sessions/" + sid
        headers = proof(client, config)
        payload = command(0)
        first = client.post(path + "/draw", json=payload, headers=headers)
        assert first.status_code == 200
        saved = client.get(path).json()
        cookies = dict(client.cookies)
        with factory() as db:
            stored = GameSessionRepository(db).get(owner, UUID(sid))
            expected_next = stored.state.deck.calls[1]
    # Independent application lifespan, signing key and database engine.
    with TestClient(create_app(settings=config), base_url=config.origin) as restarted:
        restarted.cookies.update(cookies)
        assert restarted.get(API + "/auth/me").status_code == 200
        assert restarted.get(path).json() == saved
        rejected = restarted.post(path + "/draw", json=command(1), headers=headers)
        assert rejected.status_code == 403
        assert rejected.json()["error"]["code"] == "csrf_failed"
        fresh = proof(restarted, config)
        replay = restarted.post(path + "/draw", json=payload, headers=fresh)
        assert replay.status_code == 200 and replay.json() == first.json()
        second = restarted.post(path + "/draw", json=command(1), headers=fresh)
        assert second.status_code == 200
        assert second.json()["call"] == {
            "column": expected_next.column,
            "value": expected_next.value,
        }
        resumed = restarted.get(path).json()
        assert resumed["summary"]["revision"] == 2
        assert resumed["history"] == [first.json()["call"], second.json()["call"]]


@pytest.mark.parametrize("same_request", [True, False], ids=["duplicate", "competing"])
def test_concurrent_http_draws_commit_once(prepared, same_request):
    factory, _, version = prepared
    with TestClient(create_app(settings=HTTPS), base_url=HTTPS.origin) as first:
        assert login(first, HTTPS).status_code == 200
        sid = start(first, HTTPS, version)
        path = API + "/sessions/" + sid
        with TestClient(create_app(settings=HTTPS), base_url=HTTPS.origin) as second:
            # Independent clients and signing keys, same live login session.
            second.cookies.set(HTTPS.session_cookie, first.cookies.get(HTTPS.session_cookie))
            first_headers, second_headers = proof(first, HTTPS), proof(second, HTTPS)
            payload = command(0)
            other = payload.copy() if same_request else command(0)
            barrier = Barrier(2)

            def draw(client, headers, data):
                barrier.wait(timeout=10)
                return client.post(path + "/draw", json=data, headers=headers)

            with ThreadPoolExecutor(max_workers=2) as pool:
                a = pool.submit(draw, first, first_headers, payload)
                b = pool.submit(draw, second, second_headers, other)
                results = [a.result(timeout=40), b.result(timeout=40)]
            if same_request:
                assert [r.status_code for r in results] == [200, 200]
                assert results[0].json() == results[1].json()
            else:
                assert sorted(r.status_code for r in results) == [200, 409]
                denied = next(r for r in results if r.status_code == 409)
                assert denied.json()["error"]["code"] == "revision_conflict"
            state = first.get(path).json()
            assert state["summary"]["revision"] == 1
            assert len(state["history"]) == 1
    with factory() as db:
        receipts = db.scalars(
            select(CommandReceiptRow).where(CommandReceiptRow.session_id == UUID(sid))
        ).all()
        assert len(receipts) == 1


def test_password_change_revokes_all_http_game_access(prepared):
    _, _, version = prepared
    with (
        TestClient(create_app(settings=HTTPS), base_url=HTTPS.origin) as alice,
        TestClient(create_app(settings=HTTPS), base_url=HTTPS.origin) as other,
        TestClient(create_app(settings=HTTPS), base_url=HTTPS.origin) as bob,
    ):
        assert login(alice, HTTPS).status_code == 200
        assert login(other, HTTPS).status_code == 200
        assert login(bob, HTTPS, "bob").status_code == 200
        sid = start(alice, HTTPS, version)
        path = API + "/sessions/" + sid
        drawn = alice.post(path + "/draw", json=command(0), headers=proof(alice, HTTPS))
        assert drawn.status_code == 200
        old = other.cookies.get(HTTPS.session_cookie)
        changed = alice.post(
            API + "/auth/password",
            json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
            headers=proof(alice, HTTPS),
        )
        assert changed.status_code == 200
        assert alice.cookies.get(HTTPS.session_cookie) is None
        assert other.cookies.get(HTTPS.session_cookie) == old
        for client in (alice, other):
            assert client.get(path).status_code == 401
            denied = client.post(path + "/draw", json=command(1), headers=proof(client, HTTPS))
            assert denied.status_code == 401
            assert denied.json()["error"]["code"] == "authentication_required"
        assert bob.get(API + "/games").status_code == 200
        assert bob.get(path).status_code == 404
        assert login(alice, HTTPS).status_code == 401
        assert login(alice, HTTPS, password=NEW_PASSWORD).status_code == 200
        state = alice.get(path).json()
        assert state["summary"]["revision"] == 1
        assert state["history"] == [drawn.json()["call"]]


def test_exhausted_http_round_replays_without_advancing(prepared):
    factory, _, _ = prepared
    with TestClient(create_app(settings=HTTPS), base_url=HTTPS.origin) as client:
        assert login(client, HTTPS).status_code == 200
        headers = proof(client, HTTPS)
        definition = {
            "name": "Five calls",
            "word": "BINGO",
            "free_center": False,
            "columns": [{"letter": letter, "items": ["same"]} for letter in "BINGO"],
        }
        version = client.post(API + "/games", json=definition, headers=headers)
        assert version.status_code == 201
        sid = start(client, HTTPS, version.json()["version_id"])
        path = API + "/sessions/" + sid
        calls = []
        for revision in range(5):
            result = client.post(path + "/draw", json=command(revision), headers=headers)
            assert result.status_code == 200
            calls.append(result.json()["call"])
        assert {call["column"] for call in calls} == set(range(5))
        state = client.get(path).json()
        assert state["status"] == "exhausted"
        assert state["history"] == calls
        payload = command(5)
        no_op = client.post(path + "/draw", json=payload, headers=headers)
        assert no_op.status_code == 200
        assert no_op.json()["revision"] == 5 and no_op.json()["call"] is None
        assert client.post(path + "/draw", json=payload, headers=headers).json() == no_op.json()
        assert client.get(path).json() == state
    with factory() as db:
        assert len(db.scalars(select(CommandReceiptRow)).all()) == 6
