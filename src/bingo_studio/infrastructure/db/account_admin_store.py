"""Transaction-owning account administration adapter."""

from uuid import UUID

from sqlalchemy import update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from bingo_studio.application.account_admin import (
    AccountAlreadyExists,
    AccountNotFound,
    AccountStorageError,
    ManagedAccount,
)
from bingo_studio.infrastructure.db.models import UserRow
from bingo_studio.infrastructure.db.repository_errors import RecordNotFound, RepositoryError
from bingo_studio.infrastructure.db.user_repository import (
    UserAccount,
    UsernameConflict,
    UserRepository,
)


def _managed(account: UserAccount) -> ManagedAccount:
    return ManagedAccount(account.user_id, account.username, account.enabled)


def _lock_account(db: Session, username: str) -> UUID:
    # First SQL statement is a write, matching login's account-first lock order.
    identifier = db.execute(
        update(UserRow)
        .where(UserRow.username_key == username, UserRow.username == username)
        .values(enabled=UserRow.enabled)
        .returning(UserRow.id)
    ).scalar_one_or_none()
    if not isinstance(identifier, UUID):
        raise RecordNotFound("User not found.")
    return identifier


class DatabaseAccountAdminStore:
    def __init__(self, factory: sessionmaker[Session]) -> None:
        self._factory = factory

    def create(self, username: str, password_hash: str) -> ManagedAccount:
        try:
            with self._factory.begin() as db:
                account = _managed(UserRepository(db).create(username, password_hash))
        except UsernameConflict:
            raise AccountAlreadyExists("Username is already in use.") from None
        except (RepositoryError, SQLAlchemyError):
            # A concurrent duplicate may fail the unique constraint or encounter
            # contention. Do not misclassify arbitrary integrity/commit failures.
            raise AccountStorageError("Account creation did not complete successfully.") from None
        return account

    def list_accounts(self) -> tuple[ManagedAccount, ...]:
        try:
            with self._factory() as db:
                return tuple(_managed(account) for account in UserRepository(db).list_accounts())
        except (RepositoryError, SQLAlchemyError):
            raise AccountStorageError("Account listing failed.") from None

    def reset_password(self, username: str, password_hash: str) -> ManagedAccount:
        try:
            with self._factory.begin() as db:
                user_id = _lock_account(db, username)
                account = UserRepository(db).replace_password_hash(user_id, password_hash)
                result = _managed(account)
        except RecordNotFound:
            raise AccountNotFound("Account not found.") from None
        except (RepositoryError, SQLAlchemyError):
            raise AccountStorageError("Password reset did not complete successfully.") from None
        return result

    def set_enabled(self, username: str, enabled: bool) -> ManagedAccount:
        try:
            with self._factory.begin() as db:
                user_id = _lock_account(db, username)
                result = _managed(UserRepository(db).set_enabled(user_id, enabled))
        except RecordNotFound:
            raise AccountNotFound("Account not found.") from None
        except (RepositoryError, SQLAlchemyError):
            raise AccountStorageError("Account status change did not complete.") from None
        return result
