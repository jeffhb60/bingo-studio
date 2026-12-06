"""Account and preference repositories against the actual migrated SQLite schema."""

from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete, update
from sqlalchemy.engine import URL

from bingo_studio.domain.accounts import ACCENTS, Preferences, normalize_username
from bingo_studio.infrastructure.db.connection import create_database_engine, create_session_factory
from bingo_studio.infrastructure.db.models import UserPreferenceRow, UserRow
from bingo_studio.infrastructure.db.preference_repository import PreferenceRepository
from bingo_studio.infrastructure.db.repository_errors import (
    PersistenceIntegrityError,
    RecordNotFound,
)
from bingo_studio.infrastructure.db.user_repository import UsernameConflict, UserRepository

# Deliberately non-production encoded placeholder: cryptographic validation is Phase 3.
TEST_HASH = "$argon2id$v=19$m=19456,t=2,p=1$test-salt$test-hash"
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def factory(tmp_path):
    url = URL.create("sqlite", database=str(tmp_path / "accounts.db"))
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    engine = create_database_engine(url)
    try:
        yield create_session_factory(engine)
    finally:
        engine.dispose()


@pytest.mark.parametrize("raw,expected", [("  Alice_1 ", "alice_1"), ("BOB.X-9", "bob.x-9")])
def test_username_normalization(raw, expected):
    assert normalize_username(raw) == expected


@pytest.mark.parametrize("raw", [None, "ab", "1abc", "a b", "éva", "a" * 41, "a/b", " "])
def test_invalid_username(raw):
    with pytest.raises(ValueError):
        normalize_username(raw)


@pytest.mark.parametrize(
    "changes",
    [
        {"site_title": " "},
        {"site_title": "a" * 61},
        {"site_title": None},
        {"tagline": "a" * 141},
        {"tagline": "a\x00b"},
        {"tagline": ""},
        {"accent": "blue"},
        {"accent": []},
        {"history_limit": True},
        {"history_limit": -1},
        {"history_limit": 51},
        {"history_limit": 1.0},
    ],
)
def test_invalid_preferences(changes):
    with pytest.raises(ValueError):
        Preferences(**changes)


@pytest.mark.parametrize("accent", sorted(ACCENTS))
@pytest.mark.parametrize("limit", [0, 50])
def test_legacy_preference_boundaries(accent, limit):
    value = Preferences(" " + "a" * 60 + " ", "b" * 140, accent, limit)
    assert value.site_title == "a" * 60
    assert value.history_limit == limit


def test_create_defaults_lookup_and_credentials(factory):
    with factory.begin() as db:
        users = UserRepository(db)
        alice = users.create(" ALICE ", TEST_HASH)
        bob = users.create("Bob", TEST_HASH, enabled=False)
        assert PreferenceRepository(db).get(alice.user_id) == Preferences()
        assert PreferenceRepository(db).get(bob.user_id) == Preferences()
        assert TEST_HASH not in repr(alice)
    with factory() as db:
        users = UserRepository(db)
        assert users.get(alice.user_id) == alice
        assert users.find_by_username(" ALIce ") == alice
        assert users.find_by_username("Nobody") is None
        assert users.list_accounts() == (alice, bob)
        credentials = users.credentials(alice.user_id)
        assert credentials.account == alice
        assert credentials.password_hash == TEST_HASH
        assert TEST_HASH not in repr(credentials)
        assert not users.credentials(bob.user_id).account.enabled


def test_duplicate_case_insensitive(factory):
    with factory.begin() as db:
        UserRepository(db).create("Alice", TEST_HASH)
    with pytest.raises(UsernameConflict), factory.begin() as db:
        UserRepository(db).create("  ALICE  ", TEST_HASH)
    with factory() as db:
        assert len(UserRepository(db).list_accounts()) == 1


@pytest.mark.parametrize(
    "value",
    [None, "password", "$argon2id$", "$argon2id$ a", "$argon2id$é", "$argon2id$" + "x" * 1024],
)
def test_reject_unencoded_hash(factory, value):
    with pytest.raises(ValueError, match="encoded Argon2id"), factory.begin() as db:
        UserRepository(db).create("Alice", value)


def test_enabled_validation_and_update(factory):
    with pytest.raises(ValueError, match="boolean"), factory.begin() as db:
        UserRepository(db).create("Alice", TEST_HASH, enabled=1)
    with factory.begin() as db:
        users = UserRepository(db)
        account = users.create("Alice", TEST_HASH)
        assert not users.set_enabled(account.user_id, False).enabled
        with pytest.raises(ValueError, match="boolean"):
            users.set_enabled(account.user_id, "yes")
    with factory.begin() as db:
        users = UserRepository(db)
        assert not users.get(account.user_id).enabled
        assert users.set_enabled(account.user_id, True).enabled
    with factory() as db:
        assert UserRepository(db).get(account.user_id).enabled


def test_preferences_are_scoped_and_persist(factory):
    with factory.begin() as db:
        users = UserRepository(db)
        alice = users.create("Alice", TEST_HASH)
        bob = users.create("Bob", TEST_HASH)
        prefs = PreferenceRepository(db)
        custom = Preferences(" Friday Bingo ", " Join us! ", "rose", 12)
        assert prefs.replace(alice.user_id, custom) == custom
        assert prefs.get(bob.user_id) == Preferences()
    with factory() as db:
        prefs = PreferenceRepository(db)
        assert prefs.get(alice.user_id) == custom
        assert prefs.get(bob.user_id) == Preferences()


def test_missing_and_invalid_identity(factory):
    with factory.begin() as db:
        users = UserRepository(db)
        prefs = PreferenceRepository(db)
        missing = uuid4()
        for call in (
            lambda: users.get(missing),
            lambda: users.credentials(missing),
            lambda: users.set_enabled(missing, False),
            lambda: prefs.get(missing),
            lambda: prefs.replace(missing, Preferences()),
        ):
            with pytest.raises(RecordNotFound):
                call()
        with pytest.raises(ValueError):
            prefs.get(None)
        with pytest.raises(ValueError):
            prefs.replace(missing, {})


def test_rollback_creation_and_preferences(factory):
    with pytest.raises(RuntimeError), factory.begin() as db:
        UserRepository(db).create("Alice", TEST_HASH)
        raise RuntimeError("abort")
    with factory.begin() as db:
        users = UserRepository(db)
        assert users.find_by_username("Alice") is None
        alice = users.create("Alice", TEST_HASH)
    with pytest.raises(RuntimeError), factory.begin() as db:
        PreferenceRepository(db).replace(alice.user_id, Preferences(accent="sky"))
        UserRepository(db).set_enabled(alice.user_id, False)
        raise RuntimeError("abort")
    with factory() as db:
        assert PreferenceRepository(db).get(alice.user_id) == Preferences()
        assert UserRepository(db).get(alice.user_id).enabled


@pytest.mark.parametrize("changes", [{"accent": "invalid"}, {"site_title": " padded "}])
def test_corrupt_preferences_fail_closed(factory, changes):
    with factory.begin() as db:
        alice = UserRepository(db).create("Alice", TEST_HASH)
        db.execute(
            update(UserPreferenceRow)
            .where(UserPreferenceRow.user_id == alice.user_id)
            .values(**changes)
        )
    with factory() as db, pytest.raises(PersistenceIntegrityError):
        PreferenceRepository(db).get(alice.user_id)


def test_missing_preferences_fail_closed(factory):
    with factory.begin() as db:
        alice = UserRepository(db).create("Alice", TEST_HASH)
        db.execute(delete(UserPreferenceRow).where(UserPreferenceRow.user_id == alice.user_id))
    with factory() as db, pytest.raises(PersistenceIntegrityError, match="missing"):
        PreferenceRepository(db).get(alice.user_id)


@pytest.mark.parametrize(
    "changes", [{"username": "bad username"}, {"username": "ALICE"}, {"password_hash": "plaintext"}]
)
def test_corrupt_accounts_fail_closed(factory, changes):
    with factory.begin() as db:
        alice = UserRepository(db).create("Alice", TEST_HASH)
        db.execute(update(UserRow).where(UserRow.id == alice.user_id).values(**changes))
    with factory() as db, pytest.raises(PersistenceIntegrityError):
        UserRepository(db).credentials(alice.user_id)
