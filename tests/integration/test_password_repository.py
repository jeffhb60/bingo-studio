"""Persist a real hash through the existing account adapter on either database."""

import pytest
from sqlalchemy import update

from bingo_studio.infrastructure.auth.passwords import Argon2PasswordHasher
from bingo_studio.infrastructure.db.connection import create_session_factory
from bingo_studio.infrastructure.db.models import UserRow
from bingo_studio.infrastructure.db.repository_errors import PersistenceIntegrityError
from bingo_studio.infrastructure.db.user_repository import UserRepository

PASSWORD = "test-only integration password"


def test_real_credential_round_trip(isolated_database):
    _, engine, _ = isolated_database
    factory = create_session_factory(engine)
    hasher = Argon2PasswordHasher()
    encoded = hasher.hash_password(PASSWORD)
    with factory.begin() as db:
        account = UserRepository(db).create("Alice", encoded)
    with factory() as db:
        credentials = UserRepository(db).credentials(account.user_id)
        assert credentials.account == account
        assert credentials.password_hash == encoded
        assert hasher.verify_password(PASSWORD, credentials.password_hash).valid
        assert not hasher.verify_password("incorrect", credentials.password_hash).valid
        assert PASSWORD not in repr(credentials)
        assert encoded not in repr(credentials)


def test_storage_rejects_invalid_hash_profile(isolated_database):
    _, engine, _ = isolated_database
    factory = create_session_factory(engine)
    hasher = Argon2PasswordHasher()
    encoded = hasher.hash_password(PASSWORD)
    unsafe = encoded.replace("m=65536", "m=999999999")
    with pytest.raises(ValueError, match="encoded Argon2id"), factory.begin() as db:
        UserRepository(db).create("Alice", unsafe)
    with factory.begin() as db:
        account = UserRepository(db).create("Alice", encoded)
        db.execute(
            update(UserRow).where(UserRow.id == account.user_id).values(password_hash=unsafe)
        )
    with factory() as db, pytest.raises(PersistenceIntegrityError, match="Stored credential"):
        UserRepository(db).credentials(account.user_id)
