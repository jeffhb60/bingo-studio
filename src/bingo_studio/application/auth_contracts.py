"""Internal identity and password ports; no HTTP or persistence dependencies."""

from dataclasses import dataclass, field
from typing import Protocol
from uuid import UUID

from bingo_studio.domain.accounts import normalize_username


@dataclass(frozen=True, slots=True)
class AuthenticatedIdentity:
    """Server-derived identity, constructed only after authentication succeeds.

    Construction validates shape, not authentication; never trust client input here.
    """

    user_id: UUID
    username: str

    def __post_init__(self) -> None:
        if not isinstance(self.user_id, UUID) or self.user_id.int == 0:
            raise ValueError("A valid account identifier is required.")
        if normalize_username(self.username) != self.username:
            raise ValueError("Identity username must be canonical.")


@dataclass(frozen=True, slots=True)
class PasswordVerification:
    """Internal verification result; never serialize or log replacement credentials."""

    valid: bool
    replacement_hash: str | None = field(default=None, repr=False)


class PasswordHashError(RuntimeError):
    """A cryptographic backend failure, with no credential data in the error."""


class PasswordHasher(Protocol):
    def hash_password(self, password: str) -> str: ...

    def verify_password(self, password: str, encoded_hash: str) -> PasswordVerification: ...
