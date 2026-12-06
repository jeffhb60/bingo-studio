"""Trusted account storage; authentication and authorization are later layers."""

from dataclasses import dataclass, field
from uuid import UUID, uuid4

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from bingo_studio.domain.accounts import Preferences, normalize_username
from bingo_studio.infrastructure.auth.passwords import CURRENT_PROFILE, validate_encoded_hash
from bingo_studio.infrastructure.db.game_repository import utc_now_us
from bingo_studio.infrastructure.db.models import LoginSessionRow, UserPreferenceRow, UserRow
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
        validate_encoded_hash(password_hash)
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
            validate_encoded_hash(row.password_hash)
        except ValueError:
            raise PersistenceIntegrityError("Stored credential is invalid.") from None
        return UserCredentials(_account(row), row.password_hash)

    def _revoke_sessions(self, user_id: UUID) -> None:
        # Caller holds the account write lock; login takes that same lock first.
        self._db.execute(delete(LoginSessionRow).where(LoginSessionRow.user_id == user_id))

    def set_enabled(self, user_id: UUID, enabled: bool) -> UserAccount:
        """Change account status and revoke all sessions, including on repeated requests."""
        require_owner(user_id)
        _validate_enabled(enabled)
        locked = self._db.execute(
            update(UserRow)
            .where(UserRow.id == user_id)
            .values(enabled=enabled)
            .returning(UserRow.id)
        ).scalar_one_or_none()
        if locked is None:
            raise RecordNotFound("User not found.")
        account = _account(self._find(user_id))
        self._revoke_sessions(user_id)
        return account

    def replace_password_hash(self, user_id: UUID, password_hash: str) -> UserAccount:
        """Trusted credential replacement; caller must authorize it first."""
        require_owner(user_id)
        if validate_encoded_hash(password_hash) != CURRENT_PROFILE:
            raise ValueError("Replacement credential must use the current password profile.")
        locked = self._db.execute(
            update(UserRow)
            .where(UserRow.id == user_id)
            .values(password_hash=password_hash)
            .returning(UserRow.id)
        ).scalar_one_or_none()
        if locked is None:
            raise RecordNotFound("User not found.")
        account = _account(self._find(user_id))
        self._revoke_sessions(user_id)
        return account
