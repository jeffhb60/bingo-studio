"""Exercise real Argon2id hashes, bounded parsing, and identity contracts."""

from uuid import UUID, uuid4

import pytest
from argon2 import PasswordHasher
from argon2.exceptions import HashingError, VerificationError

from bingo_studio.application.auth_contracts import AuthenticatedIdentity, PasswordHashError
from bingo_studio.domain.password_policy import encode_candidate, validate_new_password
from bingo_studio.infrastructure.auth.passwords import (
    CURRENT_PROFILE,
    LEGACY_PROFILE,
    Argon2PasswordHasher,
    validate_encoded_hash,
)

PASSWORD = "sample test password only"
LEGACY_PASSWORD = "old-password"


@pytest.fixture(scope="module")
def hasher():
    return Argon2PasswordHasher()


@pytest.fixture(scope="module")
def current_hash(hasher):
    return hasher.hash_password(PASSWORD)


@pytest.fixture(scope="module")
def legacy_hash():
    return PasswordHasher(
        time_cost=2, memory_cost=19456, parallelism=1, hash_len=32, salt_len=16
    ).hash(LEGACY_PASSWORD)


def test_identity_is_immutable_and_canonical():
    identity = AuthenticatedIdentity(uuid4(), "alice")
    assert identity.username == "alice"
    with pytest.raises(AttributeError):
        identity.username = "other"


@pytest.mark.parametrize(
    "user_id,username",
    [(None, "alice"), (UUID(int=0), "alice"), (uuid4(), " ALICE "), (uuid4(), "ab")],
)
def test_invalid_identity(user_id, username):
    with pytest.raises(ValueError):
        AuthenticatedIdentity(user_id, username)


@pytest.mark.parametrize("password", ["", None, b"password", "a" * 129, "\ud800"])
def test_invalid_candidate(password):
    with pytest.raises(ValueError):
        encode_candidate(password)


@pytest.mark.parametrize("length", [1, 12, 14])
def test_short_passwords_rejected_for_provisioning(length):
    with pytest.raises(ValueError, match="at least 15"):
        validate_new_password("x" * length)


@pytest.mark.parametrize("password", ["a" * 15, " " + "z" * 13 + " ", "😀" * 128])
def test_new_password_preserves_exact_utf8(password):
    assert validate_new_password(password) == password.encode("utf-8")


def test_real_hash_salts_and_correct_verification(hasher, current_hash):
    other = hasher.hash_password(PASSWORD)
    assert other != current_hash
    assert validate_encoded_hash(current_hash) == CURRENT_PROFILE
    result = hasher.verify_password(PASSWORD, current_hash)
    assert result.valid and result.replacement_hash is None
    assert not hasher.verify_password(PASSWORD + "!", current_hash).valid
    assert not hasher.verify_password(" " + PASSWORD, current_hash).valid
    assert PASSWORD not in current_hash


def test_unicode_spaces_and_no_normalization(hasher):
    password = " café café café "
    hashed = hasher.hash_password(password)
    assert hasher.verify_password(password, hashed).valid
    assert not hasher.verify_password(password.strip(), hashed).valid
    assert not hasher.verify_password(password.replace("é", "e\u0301"), hashed).valid


def test_verified_legacy_hash_upgrade(hasher, legacy_hash):
    assert validate_encoded_hash(legacy_hash) == LEGACY_PROFILE
    assert not hasher.verify_password("wrong", legacy_hash).valid
    result = hasher.verify_password(LEGACY_PASSWORD, legacy_hash)
    assert result.valid and result.replacement_hash is not None
    assert validate_encoded_hash(result.replacement_hash) == CURRENT_PROFILE
    assert result.replacement_hash not in repr(result)
    assert hasher.verify_password(LEGACY_PASSWORD, result.replacement_hash).valid
    assert hasher.verify_password(LEGACY_PASSWORD, result.replacement_hash).replacement_hash is None


@pytest.mark.parametrize(
    "change",
    [
        lambda h: None,
        lambda h: "plaintext",
        lambda h: "x" * 129,
        lambda h: h.replace("argon2id", "argon2i"),
        lambda h: h.replace("v=19", "v=16"),
        lambda h: h.replace("65536", "999999999"),
        lambda h: h.replace("t=3", "t=999"),
        lambda h: h.replace("p=1", "p=99"),
        lambda h: h.replace("t=3", "t=2"),
        lambda h: h + "=",
        lambda h: h[:-1],
        lambda h: h[:-1] + ":",
        lambda h: h[:-1] + "B",  # invalid unused base64 bits
    ],
)
def test_reject_malformed_or_costly_hash_before_backend(hasher, current_hash, change, monkeypatch):
    malformed = change(current_hash)

    def unexpected(*args):
        pytest.fail("Unsafe hash reached the Argon2 verification backend.")

    monkeypatch.setattr(PasswordHasher, "verify", unexpected)
    with pytest.raises(ValueError, match="encoded Argon2id"):
        validate_encoded_hash(malformed)
    assert not hasher.verify_password(PASSWORD, malformed).valid


def test_invalid_candidate_never_reaches_backend(hasher, current_hash, monkeypatch):
    def unexpected(*args):
        pytest.fail("Invalid password reached backend.")

    monkeypatch.setattr(PasswordHasher, "verify", unexpected)
    assert not hasher.verify_password("x" * 129, current_hash).valid


def test_backend_failures_are_sanitized(hasher, current_hash, monkeypatch):
    def failed_hash(*args):
        raise HashingError(PASSWORD)

    def failed_verify(*args):
        raise VerificationError(current_hash)

    monkeypatch.setattr(PasswordHasher, "hash", failed_hash)
    monkeypatch.setattr(PasswordHasher, "verify", failed_verify)
    with pytest.raises(PasswordHashError, match="Password hashing failed") as hashing:
        hasher.hash_password(PASSWORD)
    with pytest.raises(PasswordHashError, match="Password verification failed") as verifying:
        hasher.verify_password(PASSWORD, current_hash)
    assert PASSWORD not in str(hashing.value)
    assert current_hash not in str(verifying.value)
