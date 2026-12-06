"""Argon2id adapter with an explicit, bounded PHC compatibility policy."""

import base64
import re

from argon2 import PasswordHasher as Argon2Backend
from argon2 import Type
from argon2.exceptions import HashingError, InvalidHashError, VerificationError, VerifyMismatchError

from bingo_studio.application.auth_contracts import PasswordHashError, PasswordVerification
from bingo_studio.domain.password_policy import encode_candidate, validate_new_password

CURRENT_PROFILE = "m=65536,t=3,p=1"
LEGACY_PROFILE = "m=19456,t=2,p=1"
# Exactly the two reviewed parameter profiles; no user-controlled cost parameters.
_PHC = re.compile(
    r"\$argon2id\$v=19\$(m=65536,t=3,p=1|m=19456,t=2,p=1)"
    r"\$([A-Za-z0-9+/]{22})\$([A-Za-z0-9+/]{43})"
)


def _canonical_base64(value: str) -> bool:
    padded = value + "=" * (-len(value) % 4)
    decoded = base64.b64decode(padded, validate=True)
    return base64.b64encode(decoded).decode("ascii").rstrip("=") == value


def validate_encoded_hash(encoded_hash: str) -> str:
    """Return the supported profile or reject before allocating Argon2 memory.

    Structural validation cannot prove that a hash was generated from a password.
    The exact salt/digest lengths and canonical base64 are enforced by this parser.
    """
    if not isinstance(encoded_hash, str) or len(encoded_hash) > 128:
        raise ValueError("An encoded Argon2id password hash is required.")
    match = _PHC.fullmatch(encoded_hash)
    if match is None or not all(_canonical_base64(value) for value in match.groups()[1:]):
        raise ValueError("An encoded Argon2id password hash with a supported profile is required.")
    return match.group(1)


class Argon2PasswordHasher:
    """Use library-generated random salts; upgrade only a verified legacy hash."""

    def __init__(self) -> None:
        self._backend = Argon2Backend(
            time_cost=3,
            memory_cost=65536,
            parallelism=1,
            hash_len=32,
            salt_len=16,
            type=Type.ID,
        )

    def _hash(self, candidate: bytes) -> str:
        try:
            return self._backend.hash(candidate)
        except HashingError:
            raise PasswordHashError("Password hashing failed.") from None

    def hash_password(self, password: str) -> str:
        return self._hash(validate_new_password(password))

    def verify_password(self, password: str, encoded_hash: str) -> PasswordVerification:
        try:
            candidate = encode_candidate(password)
            profile = validate_encoded_hash(encoded_hash)
        except ValueError:
            return PasswordVerification(False)
        try:
            self._backend.verify(encoded_hash, candidate)
        except (VerifyMismatchError, InvalidHashError):
            return PasswordVerification(False)
        except VerificationError:
            raise PasswordHashError("Password verification failed.") from None
        # Rehash does not enforce the new minimum on an already verified legacy password.
        # The service will persist the replacement only after rechecking account state.
        replacement = self._hash(candidate) if profile == LEGACY_PROFILE else None
        return PasswordVerification(True, replacement)
