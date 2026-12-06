"""Real credential verification and durable revocation on either database engine."""

import hashlib
from uuid import uuid4

import pytest
from alembic import command
from argon2 import PasswordHasher, Type
from sqlalchemy import func, inspect, select, update
from sqlalchemy.exc import IntegrityError

from bingo_studio.infrastructure.auth.login import SESSION_LIFETIME_US, AuthenticationService
from bingo_studio.infrastructure.auth.passwords import CURRENT_PROFILE, Argon2PasswordHasher
from bingo_studio.infrastructure.db.connection import create_database_engine, create_session_factory
from bingo_studio.infrastructure.db.models import LoginSessionRow, UserRow
from bingo_studio.infrastructure.db.user_repository import UserRepository

PASSWORD = "test-only authentication password"


@pytest.fixture(scope="module")
def hasher():
    return Argon2PasswordHasher()


@pytest.fixture(scope="module")
def encoded(hasher):
    return hasher.hash_password(PASSWORD)


@pytest.fixture
def setup(isolated_database, hasher, encoded):
    url, engine, config = isolated_database
    factory = create_session_factory(engine)
    with factory.begin() as db:
        alice = UserRepository(db).create("Alice", encoded)
        bob = UserRepository(db).create("Bob", encoded, enabled=False)
    clock = [1_000_000]
    service = AuthenticationService(factory, hasher=hasher, clock=lambda: clock[0])
    return url, factory, config, service, clock, alice, bob


def count_sessions(factory):
    with factory() as db:
        return db.scalar(select(func.count()).select_from(LoginSessionRow))


def test_login_and_restart_restore(setup, hasher):
    url, factory, _, service, clock, alice, _ = setup
    grant = service.login(" ALICE ", PASSWORD)
    assert grant is not None
    assert grant.identity.user_id == alice.user_id
    assert grant.expires_at_us == clock[0] + SESSION_LIFETIME_US
    assert grant.token not in repr(grant)
    assert len(grant.token) == 43
    with factory() as db:
        row = db.scalars(select(LoginSessionRow)).one()
        assert row.token_digest == hashlib.sha256(grant.token.encode("ascii")).hexdigest()
        assert row.token_digest != grant.token
        assert row.user_id == alice.user_id
    # Independent engine and service: no in-memory session state is needed.
    engine = create_database_engine(url)
    try:
        restarted = AuthenticationService(
            create_session_factory(engine), hasher=hasher, clock=lambda: clock[0]
        )
        assert restarted.resolve(grant.token) == grant.identity
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("username", "password"),
    [
        ("alice", "incorrect"),
        ("bob", PASSWORD),
        ("missing", PASSWORD),
        ("!invalid", PASSWORD),
        ("a" * 257, PASSWORD),
        ("alice", ""),
        ("alice", "x" * 129),
        ("alice", "\ud800"),
    ],
)
def test_generic_denial_creates_no_session(setup, username, password):
    _, factory, _, service, _, _, _ = setup
    assert service.login(username, password) is None
    assert count_sessions(factory) == 0


def test_missing_disabled_and_corrupt_accounts_do_dummy_work(setup, monkeypatch, hasher):
    _, factory, _, service, _, alice, _ = setup
    original = hasher.verify_password
    calls = []

    def spy(password, encoded_hash):
        calls.append(encoded_hash)
        return original(password, encoded_hash)

    monkeypatch.setattr(hasher, "verify_password", spy)
    assert service.login("missing", PASSWORD) is None
    assert service.login("bob", PASSWORD) is None
    with factory.begin() as db:
        db.execute(update(UserRow).where(UserRow.id == alice.user_id).values(password_hash="bad"))
    assert service.login("alice", PASSWORD) is None
    assert len(calls) == 3
    assert len(set(calls)) == 1
    assert count_sessions(factory) == 0


def test_independent_sessions_logout_and_unknown_tokens(setup):
    _, factory, _, service, _, _, _ = setup
    first = service.login("alice", PASSWORD)
    second = service.login("alice", PASSWORD)
    assert first is not None and second is not None
    assert first.token != second.token
    for token in (None, "", "a" * 44, "!" * 43, "a" * 43):
        assert service.resolve(token) is None
        service.logout(token)
    assert count_sessions(factory) == 2
    service.logout(first.token)
    service.logout(first.token)
    assert service.resolve(first.token) is None
    assert service.resolve(second.token) == second.identity
    assert count_sessions(factory) == 1


def test_expiry_boundary_and_prune(setup):
    _, factory, _, service, clock, _, _ = setup
    first = service.login("alice", PASSWORD)
    assert first is not None
    clock[0] += 1
    second = service.login("alice", PASSWORD)
    assert second is not None
    clock[0] = first.expires_at_us - 1
    assert service.resolve(first.token) == first.identity
    assert service.prune_expired() == 0
    clock[0] += 1
    assert service.resolve(first.token) is None
    assert service.resolve(second.token) == second.identity
    assert service.prune_expired() == 1
    assert count_sessions(factory) == 1


def test_disabled_user_cannot_resolve_session(setup):
    _, factory, _, service, _, alice, _ = setup
    grant = service.login("alice", PASSWORD)
    assert grant is not None
    with factory.begin() as db:
        UserRepository(db).set_enabled(alice.user_id, False)
    assert service.resolve(grant.token) is None
    assert service.login("alice", PASSWORD) is None


def test_verified_legacy_hash_upgrades_atomically(setup, hasher):
    _, factory, _, service, _, alice, _ = setup
    legacy = PasswordHasher(
        time_cost=2, memory_cost=19456, parallelism=1, hash_len=32, salt_len=16, type=Type.ID
    ).hash("legacy password")
    with factory.begin() as db:
        db.execute(update(UserRow).where(UserRow.id == alice.user_id).values(password_hash=legacy))
    assert service.login("alice", "wrong") is None
    with factory() as db:
        assert UserRepository(db).credentials(alice.user_id).password_hash == legacy
    grant = service.login("alice", "legacy password")
    assert grant is not None
    with factory() as db:
        upgraded = UserRepository(db).credentials(alice.user_id).password_hash
    assert CURRENT_PROFILE in upgraded
    assert upgraded != legacy
    assert hasher.verify_password("legacy password", upgraded).valid
    assert service.resolve(grant.token) == grant.identity


@pytest.mark.parametrize("change", ["disable", "password"])
def test_account_change_between_verification_and_issue(setup, hasher, monkeypatch, change):
    _, factory, _, service, _, alice, _ = setup
    original = hasher.verify_password
    replacement = hasher.hash_password("different test-only password")

    def verify(password, encoded_hash):
        result = original(password, encoded_hash)
        with factory.begin() as db:
            row = update(UserRow).where(UserRow.id == alice.user_id)
            db.execute(
                row.values(enabled=False)
                if change == "disable"
                else row.values(password_hash=replacement)
            )
        return result

    monkeypatch.setattr(hasher, "verify_password", verify)
    assert service.login("alice", PASSWORD) is None
    assert count_sessions(factory) == 0


def test_token_collision_rolls_back_rehash(setup, monkeypatch):
    _, factory, _, service, _, alice, _ = setup
    grant = service.login("alice", PASSWORD)
    assert grant is not None
    legacy = PasswordHasher(
        time_cost=2, memory_cost=19456, parallelism=1, hash_len=32, salt_len=16, type=Type.ID
    ).hash(PASSWORD)
    with factory.begin() as db:
        db.execute(update(UserRow).where(UserRow.id == alice.user_id).values(password_hash=legacy))
    monkeypatch.setattr(
        "bingo_studio.infrastructure.auth.login.secrets.token_urlsafe", lambda _: grant.token
    )
    with pytest.raises(IntegrityError):
        service.login("alice", PASSWORD)
    with factory() as db:
        assert UserRepository(db).credentials(alice.user_id).password_hash == legacy
    assert count_sessions(factory) == 1


def test_migration_0002_preserves_accounts_and_only_drops_sessions(setup):
    _, factory, config, service, _, alice, _ = setup
    grant = service.login("alice", PASSWORD)
    assert grant is not None
    engine = factory.kw["bind"]
    engine.dispose()
    command.downgrade(config, "0001")
    assert "login_sessions" not in inspect(engine).get_table_names()
    with factory() as db:
        assert UserRepository(db).get(alice.user_id) == alice
    engine.dispose()
    command.upgrade(config, "head")
    command.check(config)
    assert service.resolve(grant.token) is None
    assert count_sessions(factory) == 0


@pytest.mark.parametrize("kind", ["unknown_user", "digest_length", "expiry"])
def test_session_database_constraints(setup, kind):
    _, factory, _, _, _, alice, _ = setup
    with pytest.raises(IntegrityError), factory.begin() as db:
        db.add(
            LoginSessionRow(
                token_digest="short" if kind == "digest_length" else "a" * 64,
                user_id=uuid4() if kind == "unknown_user" else alice.user_id,
                created_at_us=10,
                expires_at_us=10 if kind == "expiry" else 11,
            )
        )


def test_corrupt_identity_cannot_resolve(setup):
    _, factory, _, service, _, alice, _ = setup
    grant = service.login("alice", PASSWORD)
    assert grant is not None
    with factory.begin() as db:
        db.execute(
            update(UserRow)
            .where(UserRow.id == alice.user_id)
            .values(username="bad!", username_key="bad!")
        )
    assert service.resolve(grant.token) is None


def test_invalid_generated_token_rolls_back(setup, monkeypatch):
    _, factory, _, service, _, _, _ = setup
    monkeypatch.setattr(
        "bingo_studio.infrastructure.auth.login.secrets.token_urlsafe", lambda _: ""
    )
    with pytest.raises(RuntimeError, match="Session token generation failed"):
        service.login("alice", PASSWORD)
    assert count_sessions(factory) == 0
