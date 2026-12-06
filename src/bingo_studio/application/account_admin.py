"""Host-only account lifecycle use cases, independent of CLI and database."""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from bingo_studio.application.auth_contracts import PasswordHasher
from bingo_studio.domain.accounts import normalize_username
from bingo_studio.domain.password_policy import validate_new_password


@dataclass(frozen=True, slots=True)
class ManagedAccount:
    user_id: UUID
    username: str
    enabled: bool


class AccountAlreadyExists(Exception):
    """A normalized username is already registered."""


class AccountNotFound(Exception):
    """The requested account does not exist."""


class AccountStorageError(Exception):
    """An account storage operation did not complete successfully."""


class AccountAdminStore(Protocol):
    def create(self, username: str, password_hash: str) -> ManagedAccount: ...

    def list_accounts(self) -> tuple[ManagedAccount, ...]: ...

    def reset_password(self, username: str, password_hash: str) -> ManagedAccount: ...

    def set_enabled(self, username: str, enabled: bool) -> ManagedAccount: ...


class AccountAdministration:
    """Trusted administrator operations, never a public registration service."""

    def __init__(self, store: AccountAdminStore, hasher: PasswordHasher) -> None:
        self._store = store
        self._hasher = hasher

    def create(self, username: str, password: str) -> ManagedAccount:
        name = normalize_username(username)
        validate_new_password(password)
        # Expensive hashing precedes the store's short write transaction.
        return self._store.create(name, self._hasher.hash_password(password))

    def list_accounts(self) -> tuple[ManagedAccount, ...]:
        return self._store.list_accounts()

    def reset_password(self, username: str, password: str) -> ManagedAccount:
        name = normalize_username(username)
        validate_new_password(password)
        return self._store.reset_password(name, self._hasher.hash_password(password))

    def set_enabled(self, username: str, enabled: bool) -> ManagedAccount:
        if type(enabled) is not bool:
            raise ValueError("Enabled must be a boolean.")
        return self._store.set_enabled(normalize_username(username), enabled)
