"""Trusted account storage; authentication and authorization are later layers."""

from dataclasses import dataclass, field
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from bingo_studio.domain.accounts import Preferences, normalize_username
from bingo_studio.infrastructure.db.game_repository import utc_now_us
from bingo_studio.infrastructure.db.models import UserPreferenceRow, UserRow
from bingo_studio.infrastructure.db.repository_errors import (
    PersistenceIntegrityError,
    RecordNotFound,
    RepositoryError,
    require_owner,
)


class UsernameConflict(RepositoryError):
    """The normalized username is already in use."""


@dataclass(frozen=True, slots=True)
class UserAccount:
    user_id: UUID
    username: str
    enabled: bool
    created_at_us: int


@dataclass(frozen=True, slots=True)
class UserCredentials:
    """Internal authentication data. Never serialize or log this record."""

    account: UserAccount
    password_hash: str = field(repr=False)


def _account(row: UserRow) -> UserAccount:
    try:
        normalized = normalize_username(row.username)
    except ValueError:
        raise PersistenceIntegrityError("Stored username is invalid.") from None
    if normalized != row.username or normalized != row.username_key:
        raise PersistenceIntegrityError("Stored username is not canonical.")
    return UserAccount(row.id, row.username, row.enabled, row.created_at_us)


def _validate_hash(password_hash: str) -> None:
    # Only a basic storage guard, not cryptographic verification. Phase 3 owns
    # generation, parameter validation, verification and session revocation.
    if (
        not isinstance(password_hash, str)
        or not password_hash.startswith("$argon2id$")
        or len(password_hash) <= len("$argon2id$")
        or len(password_hash) > 1024
        or not password_hash.isascii()
        or any(ord(char) < 33 or ord(char) > 126 for char in password_hash)
    ):
        raise ValueError("An encoded Argon2id password hash is required.")


def _validate_enabled(enabled: bool) -> None:
    if type(enabled) is not bool:
        raise ValueError("Enabled must be a boolean.")


class UserRepository:
    """Host-side trusted operations; caller owns the transaction."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def _find(self, user_id: UUID) -> UserRow:
        require_owner(user_id)
        row = self._db.scalar(
            select(UserRow).where(UserRow.id == user_id).execution_options(populate_existing=True)
        )
        if row is None:
            raise RecordNotFound("User not found.")
        return row

    def create(self, username: str, password_hash: str, *, enabled: bool = True) -> UserAccount:
        name = normalize_username(username)
        _validate_hash(password_hash)
        _validate_enabled(enabled)
        if self._db.scalar(select(UserRow.id).where(UserRow.username_key == name)) is not None:
            raise UsernameConflict("Username is already in use.")
        row = UserRow(
            id=uuid4(),
            username=name,
            username_key=name,
            password_hash=password_hash,
            enabled=enabled,
            created_at_us=utc_now_us(),
        )
        self._db.add(row)
        self._db.flush()
        defaults = Preferences()
        self._db.add(
            UserPreferenceRow(
                user_id=row.id,
                site_title=defaults.site_title,
                tagline=defaults.tagline,
                accent=defaults.accent,
                history_limit=defaults.history_limit,
            )
        )
        self._db.flush()
        return _account(row)

    def get(self, user_id: UUID) -> UserAccount:
        return _account(self._find(user_id))

    def find_by_username(self, username: str) -> UserAccount | None:
        row = self._db.scalar(
            select(UserRow)
            .where(UserRow.username_key == normalize_username(username))
            .execution_options(populate_existing=True)
        )
        return None if row is None else _account(row)

    def list_accounts(self) -> tuple[UserAccount, ...]:
        rows = self._db.scalars(
            select(UserRow).order_by(UserRow.username_key).execution_options(populate_existing=True)
        ).all()
        return tuple(_account(row) for row in rows)

    def credentials(self, user_id: UUID) -> UserCredentials:
        row = self._find(user_id)
        try:
            _validate_hash(row.password_hash)
        except ValueError:
            raise PersistenceIntegrityError("Stored credential is invalid.") from None
        return UserCredentials(_account(row), row.password_hash)

    def set_enabled(self, user_id: UUID, enabled: bool) -> UserAccount:
        _validate_enabled(enabled)
        row = self._find(user_id)
        account = _account(row)
        row.enabled = enabled
        self._db.flush()
        return UserAccount(account.user_id, account.username, enabled, account.created_at_us)
