"""Password replacement and account status changes revoke sessions atomically."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from bingo_studio.application.account_admin import (
    AccountAdministration,
    AccountNotFound,
    AccountStorageError,
)
from bingo_studio.cli import accounts
from bingo_studio.infrastructure.auth import login
from bingo_studio.infrastructure.auth.login import AuthenticationService
from bingo_studio.infrastructure.auth.passwords import Argon2PasswordHasher
from bingo_studio.infrastructure.db import account_admin_store
from bingo_studio.infrastructure.db.account_admin_store import DatabaseAccountAdminStore
from bingo_studio.infrastructure.db.connection import create_session_factory
from bingo_studio.infrastructure.db.models import LoginSessionRow
from bingo_studio.infrastructure.db.repository_errors import RecordNotFound
from bingo_studio.infrastructure.db.user_repository import UserRepository

OLD = "old test-only password"
NEW = "new test-only password"
OTHER = "other test-only password"


@pytest.fixture(scope="module")
def hasher():
    return Argon2PasswordHasher()


@pytest.fixture(scope="module")
def original_hash(hasher):
    return hasher.hash_password(OLD)


@pytest.fixture
def setup(isolated_database, hasher, original_hash):
    _, engine, _ = isolated_database
    factory = create_session_factory(engine)
    with factory.begin() as db:
        alice = UserRepository(db).create("alice", original_hash)
        bob = UserRepository(db).create("bob", original_hash)
    admin = AccountAdministration(DatabaseAccountAdminStore(factory), hasher)
    clock = [1_000_000]
    auth = AuthenticationService(factory, hasher=hasher, clock=lambda: clock[0])
    return factory, admin, auth, clock, alice, bob


def grant(auth, username="alice", password=OLD):
    result = auth.login(username, password)
    assert result is not None
    return result


def sessions(factory, user_id):
    with factory() as db:
        return tuple(db.scalars(select(LoginSessionRow).where(LoginSessionRow.user_id == user_id)))


def test_admin_reset_revokes_only_target(setup):
    factory, admin, auth, _, alice, bob = setup
    first = grant(auth)
    second = grant(auth)
    other = grant(auth, "bob")
    result = admin.reset_password(" ALICE ", NEW)
    assert result.user_id == alice.user_id and result.enabled
    assert auth.resolve(first.token) is None
    assert auth.resolve(second.token) is None
    assert not sessions(factory, alice.user_id)
    assert len(sessions(factory, bob.user_id)) == 1
    assert auth.resolve(other.token) == other.identity
    assert auth.login("alice", OLD) is None
    assert grant(auth, password=NEW).identity == first.identity


def test_disable_enable_never_resurrects_sessions(setup):
    factory, admin, auth, _, alice, _ = setup
    first = grant(auth)
    second = grant(auth)
    other = grant(auth, "bob")
    assert not admin.set_enabled("ALICE", False).enabled
    assert not sessions(factory, alice.user_id)
    assert auth.login("alice", OLD) is None
    assert auth.resolve(first.token) is None
    assert not admin.set_enabled("alice", False).enabled
    assert admin.set_enabled("alice", True).enabled
    assert auth.resolve(first.token) is None
    assert auth.resolve(second.token) is None
    assert auth.resolve(other.token) == other.identity
    fresh = grant(auth)
    assert admin.set_enabled("alice", True).enabled
    assert auth.resolve(fresh.token) is None


def test_low_level_status_and_hash_update_revoke(setup, hasher):
    factory, _, auth, _, alice, _ = setup
    old = grant(auth)
    with factory.begin() as db:
        UserRepository(db).set_enabled(alice.user_id, False)
        UserRepository(db).set_enabled(alice.user_id, True)
    assert auth.resolve(old.token) is None
    fresh = grant(auth)
    replacement = hasher.hash_password(NEW)
    with factory.begin() as db:
        UserRepository(db).replace_password_hash(alice.user_id, replacement)
    assert auth.resolve(fresh.token) is None
    assert grant(auth, password=NEW).identity == old.identity


def test_self_change_uses_session_identity_and_revokes_every_device(setup):
    factory, _, auth, _, alice, _ = setup
    first = grant(auth)
    second = grant(auth)
    other = grant(auth, "bob")
    assert auth.change_password(first.token, OLD, NEW)
    assert auth.resolve(first.token) is None
    assert auth.resolve(second.token) is None
    assert not sessions(factory, alice.user_id)
    assert auth.resolve(other.token) == other.identity
    assert auth.login("alice", OLD) is None
    assert grant(auth, password=NEW).identity == first.identity
    assert not auth.change_password(first.token, NEW, OTHER)


def test_wrong_current_password_preserves_sessions_and_hash(setup, original_hash):
    factory, _, auth, _, alice, _ = setup
    first = grant(auth)
    assert not auth.change_password(first.token, "incorrect", NEW)
    assert not auth.change_password(first.token, "x" * 129, NEW)
    with factory() as db:
        assert UserRepository(db).credentials(alice.user_id).password_hash == original_hash
    assert auth.resolve(first.token) == first.identity


@pytest.mark.parametrize("token", [None, "bad", "a" * 43])
def test_unauthenticated_change_denied(setup, token):
    _, _, auth, _, _, _ = setup
    assert not auth.change_password(token, OLD, NEW)


def test_expired_and_logged_out_sessions_cannot_change(setup):
    _, _, auth, clock, _, _ = setup
    first = grant(auth)
    second = grant(auth)
    auth.logout(second.token)
    assert not auth.change_password(second.token, OLD, NEW)
    clock[0] = first.expires_at_us
    assert not auth.change_password(first.token, OLD, NEW)
    assert grant(auth).identity == first.identity


def test_invalid_password_policy_does_not_mutate(setup):
    _, admin, auth, _, _, _ = setup
    first = grant(auth)
    with pytest.raises(ValueError):
        auth.change_password(first.token, OLD, "short")
    with pytest.raises(ValueError):
        admin.reset_password("alice", "short")
    assert auth.resolve(first.token) == first.identity


def test_admin_missing_and_invalid_status(setup):
    _, admin, _, _, _, _ = setup
    with pytest.raises(AccountNotFound):
        admin.reset_password("missing", NEW)
    with pytest.raises(AccountNotFound):
        admin.set_enabled("missing", False)
    with pytest.raises(ValueError):
        admin.set_enabled("alice", 1)


def test_low_level_invalid_or_missing_replacement(setup, original_hash):
    factory, _, _, _, _, _ = setup
    with factory.begin() as db, pytest.raises(ValueError):
        UserRepository(db).replace_password_hash(uuid4(), "not a hash")
    with factory.begin() as db, pytest.raises(RecordNotFound):
        UserRepository(db).replace_password_hash(uuid4(), original_hash)


@pytest.mark.parametrize("operation", ["reset", "disable", "self"])
def test_failed_revocation_rolls_back_account_and_sessions(setup, monkeypatch, operation):
    factory, admin, auth, _, alice, _ = setup
    first = grant(auth)
    second = grant(auth)
    original = UserRepository._revoke_sessions

    def fail_after_delete(self, user_id):
        original(self, user_id)
        raise SQLAlchemyError("sensitive backend value")

    monkeypatch.setattr(UserRepository, "_revoke_sessions", fail_after_delete)
    if operation == "self":
        with pytest.raises(SQLAlchemyError):
            auth.change_password(first.token, OLD, NEW)
    else:
        with pytest.raises(AccountStorageError) as exc:
            if operation == "reset":
                admin.reset_password("alice", NEW)
            else:
                admin.set_enabled("alice", False)
        assert "sensitive" not in str(exc.value)
    assert len(sessions(factory, alice.user_id)) == 2
    assert auth.resolve(first.token) == first.identity
    assert auth.resolve(second.token) == second.identity
    assert grant(auth).identity == first.identity
    assert auth.login("alice", NEW) is None


@pytest.mark.parametrize("operation", ["reset", "disable"])
def test_concurrent_login_cannot_issue_after_account_change(setup, hasher, monkeypatch, operation):
    factory, admin, auth, _, alice, _ = setup
    verified = Event()
    proceed = Event()
    original = hasher.verify_password

    def paused_verify(password, encoded_hash):
        result = original(password, encoded_hash)
        verified.set()
        assert proceed.wait(timeout=10)
        return result

    monkeypatch.setattr(hasher, "verify_password", paused_verify)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(auth.login, "alice", OLD)
        try:
            assert verified.wait(timeout=10)
            if operation == "reset":
                admin.reset_password("alice", NEW)
            else:
                admin.set_enabled("alice", False)
        finally:
            proceed.set()
        assert future.result(timeout=10) is None
    assert not sessions(factory, alice.user_id)


@pytest.mark.parametrize("operation", ["logout", "expiry", "reset", "disable"])
def test_change_rechecks_session_and_credentials_after_password_work(
    setup, hasher, monkeypatch, operation
):
    _, admin, auth, clock, _, _ = setup
    first = grant(auth)
    original = hasher.verify_password

    def interleaved_verify(password, encoded_hash):
        result = original(password, encoded_hash)
        if operation == "logout":
            auth.logout(first.token)
        elif operation == "expiry":
            clock[0] = first.expires_at_us
        elif operation == "reset":
            admin.reset_password("alice", OTHER)
        else:
            admin.set_enabled("alice", False)
        return result

    with monkeypatch.context() as patch:
        patch.setattr(hasher, "verify_password", interleaved_verify)
        assert not auth.change_password(first.token, OLD, NEW)
    assert auth.resolve(first.token) is None
    assert auth.login("alice", NEW) is None
    if operation == "reset":
        assert grant(auth, password=OTHER).identity == first.identity
    elif operation == "disable":
        assert auth.login("alice", OLD) is None
    else:
        assert grant(auth).identity == first.identity


def test_cli_lifecycle_commands(isolated_database, monkeypatch, capsys):
    url, engine, _ = isolated_database
    monkeypatch.setattr(accounts, "database_url", lambda: url)
    monkeypatch.setattr(accounts, "_prompt_password", lambda: OLD)
    assert accounts.main(["create", "alice"]) == 0
    capsys.readouterr()
    auth = AuthenticationService(create_session_factory(engine))
    first = grant(auth)
    monkeypatch.setattr(accounts, "_prompt_password", lambda: NEW)
    assert accounts.main(["reset-password", "alice"]) == 0
    result = capsys.readouterr()
    assert "All login sessions revoked" in result.out
    assert NEW not in result.out and NEW not in result.err
    assert auth.resolve(first.token) is None
    second = grant(auth, password=NEW)
    assert accounts.main(["disable", "alice"]) == 0
    assert "Disabled account: alice" in capsys.readouterr().out
    assert accounts.main(["enable", "alice"]) == 0
    assert "Enabled account: alice" in capsys.readouterr().out
    assert auth.resolve(second.token) is None
    assert grant(auth, password=NEW).identity == first.identity
    assert accounts.main(["disable", "missing"]) == 1
    assert capsys.readouterr().err == "Account not found.\n"


def test_reset_disabled_account_preserves_disabled_status(setup):
    _, admin, auth, _, _, _ = setup
    assert not admin.set_enabled("alice", False).enabled
    assert not admin.reset_password("alice", NEW).enabled
    assert auth.login("alice", NEW) is None
    assert admin.set_enabled("alice", True).enabled
    assert grant(auth, password=NEW).identity.username == "alice"


def test_login_issuing_during_reset_is_revoked(setup, monkeypatch):
    factory, admin, auth, _, alice, _ = setup
    locked = Event()
    reset_started = Event()
    release = Event()
    original_token = login.secrets.token_urlsafe
    original_lock = account_admin_store._lock_account

    def pause_after_account_lock(size):
        locked.set()
        assert release.wait(timeout=10)
        return original_token(size)

    def signal_reset(db, username):
        reset_started.set()
        return original_lock(db, username)

    monkeypatch.setattr(login.secrets, "token_urlsafe", pause_after_account_lock)
    monkeypatch.setattr(account_admin_store, "_lock_account", signal_reset)
    with ThreadPoolExecutor(max_workers=2) as pool:
        issued = pool.submit(auth.login, "alice", OLD)
        try:
            assert locked.wait(timeout=10)
            reset = pool.submit(admin.reset_password, "alice", NEW)
            assert reset_started.wait(timeout=10)
        finally:
            release.set()
        first = issued.result(timeout=10)
        assert first is not None
        assert reset.result(timeout=10).user_id == alice.user_id
    assert auth.resolve(first.token) is None
    assert not sessions(factory, alice.user_id)


def test_two_self_changes_from_same_old_credential_only_one_succeeds(setup, hasher, monkeypatch):
    _, _, auth, _, _, _ = setup
    first = grant(auth)
    second = grant(auth)
    barrier = Barrier(2, timeout=10)
    original = hasher.verify_password

    def synchronize(password, encoded_hash):
        result = original(password, encoded_hash)
        barrier.wait()
        return result

    with monkeypatch.context() as patch:
        patch.setattr(hasher, "verify_password", synchronize)
        with ThreadPoolExecutor(max_workers=2) as pool:
            a = pool.submit(auth.change_password, first.token, OLD, NEW)
            b = pool.submit(auth.change_password, second.token, OLD, OTHER)
            results = (a.result(timeout=15), b.result(timeout=15))
    assert sum(results) == 1
    assert auth.resolve(first.token) is None
    assert auth.resolve(second.token) is None
    assert auth.login("alice", OLD) is None
    assert grant(auth, password=NEW if results[0] else OTHER).identity == first.identity
