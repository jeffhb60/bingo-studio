"""Host provisioning uses real hashes and committed account/default preference writes."""

from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from bingo_studio.application.account_admin import (
    AccountAdministration,
    AccountAlreadyExists,
    AccountStorageError,
)
from bingo_studio.cli import accounts
from bingo_studio.domain.accounts import Preferences
from bingo_studio.infrastructure.auth.login import AuthenticationService
from bingo_studio.infrastructure.auth.passwords import CURRENT_PROFILE, Argon2PasswordHasher
from bingo_studio.infrastructure.db.account_admin_store import DatabaseAccountAdminStore
from bingo_studio.infrastructure.db.connection import create_session_factory
from bingo_studio.infrastructure.db.models import UserPreferenceRow, UserRow
from bingo_studio.infrastructure.db.preference_repository import PreferenceRepository
from bingo_studio.infrastructure.db.user_repository import UserRepository

PASSWORD = "Test only: a long password!"


@pytest.fixture
def setup(isolated_database):
    _, engine, _ = isolated_database
    factory = create_session_factory(engine)
    admin = AccountAdministration(DatabaseAccountAdminStore(factory), Argon2PasswordHasher())
    return factory, admin


def test_provision_and_login(setup):
    factory, admin = setup
    assert admin.list_accounts() == ()
    account = admin.create("  Alice.Test  ", PASSWORD)
    assert account.username == "alice.test"
    assert account.enabled
    assert admin.list_accounts() == (account,)
    with factory() as db:
        credentials = UserRepository(db).credentials(account.user_id)
        assert credentials.password_hash != PASSWORD
        assert CURRENT_PROFILE in credentials.password_hash
        assert PreferenceRepository(db).get(account.user_id) == Preferences()
    login = AuthenticationService(factory)
    assert login.login("alice.test", "wrong password") is None
    grant = login.login("ALICE.TEST", PASSWORD)
    assert grant is not None
    assert grant.identity.user_id == account.user_id


def test_duplicate_is_canonical_and_does_not_replace(setup):
    factory, admin = setup
    first = admin.create("alice", PASSWORD)
    with pytest.raises(AccountAlreadyExists):
        admin.create(" ALICE ", "another test password")
    assert admin.list_accounts() == (first,)
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(UserPreferenceRow)) == 1
    assert AuthenticationService(factory).login("alice", PASSWORD) is not None


@pytest.mark.parametrize(
    ("username", "password"),
    [("!invalid", PASSWORD), ("alice", "too short"), ("alice", "x" * 129)],
)
def test_invalid_inputs_never_create_accounts(setup, username, password):
    _, admin = setup
    with pytest.raises(ValueError):
        admin.create(username, password)
    assert admin.list_accounts() == ()


def test_failure_after_flush_rolls_back_both_records(setup, monkeypatch):
    factory, admin = setup
    original = UserRepository.create

    def fail_after_flush(self, *args, **kwargs):
        original(self, *args, **kwargs)
        raise SQLAlchemyError("sensitive internal error")

    monkeypatch.setattr(UserRepository, "create", fail_after_flush)
    with pytest.raises(AccountStorageError, match="creation did not complete") as exc:
        admin.create("alice", PASSWORD)
    assert "sensitive" not in str(exc.value)
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(UserRow)) == 0
        assert db.scalar(select(func.count()).select_from(UserPreferenceRow)) == 0


def test_list_has_no_credentials_and_includes_disabled(setup):
    factory, admin = setup
    z = admin.create("zebra", PASSWORD)
    a = admin.create("alice", PASSWORD)
    with factory.begin() as db:
        UserRepository(db).set_enabled(z.user_id, False)
    items = admin.list_accounts()
    assert [item.username for item in items] == ["alice", "zebra"]
    assert items[0] == a
    assert items[1].enabled is False
    assert not hasattr(items[0], "password_hash")


def test_cli_create_and_list(isolated_database, monkeypatch, capsys):
    url, _, _ = isolated_database
    monkeypatch.setattr(accounts, "database_url", lambda: url)
    monkeypatch.setattr(accounts, "_prompt_password", lambda: PASSWORD)
    assert accounts.main(["list"]) == 0
    assert capsys.readouterr().out == "No accounts found.\n"
    assert accounts.main(["create", "ALICE"]) == 0
    created = capsys.readouterr().out
    assert created.startswith("Created account: alice (")
    assert PASSWORD not in created
    assert accounts.main(["list"]) == 0
    name, state, identifier = capsys.readouterr().out.strip().split("\t")
    assert (name, state) == ("alice", "enabled")
    assert isinstance(UUID(identifier), UUID)
    assert accounts.main(["create", "alice"]) == 1
    result = capsys.readouterr()
    assert result.out == ""
    assert result.err == "Username is already in use.\n"


def test_cli_cancel_and_invalid_password(isolated_database, monkeypatch, capsys):
    url, engine, _ = isolated_database
    monkeypatch.setattr(accounts, "database_url", lambda: url)

    def cancel():
        raise accounts.PasswordEntryError("Passwords do not match.")

    monkeypatch.setattr(accounts, "_prompt_password", cancel)
    assert accounts.main(["create", "alice"]) == 1
    assert capsys.readouterr().err == "Passwords do not match.\n"
    monkeypatch.setattr(accounts, "_prompt_password", lambda: "short")
    assert accounts.main(["create", "alice"]) == 1
    assert "Password must contain 15-128 characters" in capsys.readouterr().err
    with create_session_factory(engine)() as db:
        assert db.scalar(select(func.count()).select_from(UserRow)) == 0


def test_listing_storage_failure_is_sanitized(setup, monkeypatch):
    _, admin = setup

    def fail(self):
        raise SQLAlchemyError("sensitive database URL")

    monkeypatch.setattr(UserRepository, "list_accounts", fail)
    with pytest.raises(AccountStorageError, match="Account listing failed") as exc:
        admin.list_accounts()
    assert "sensitive" not in str(exc.value)
