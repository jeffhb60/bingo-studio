"""Transaction-owning account administration adapter."""

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from bingo_studio.application.account_admin import (
    AccountAlreadyExists,
    AccountStorageError,
    ManagedAccount,
)
from bingo_studio.infrastructure.db.repository_errors import RepositoryError
from bingo_studio.infrastructure.db.user_repository import (
    UserAccount,
    UsernameConflict,
    UserRepository,
)


def _managed(account: UserAccount) -> ManagedAccount:
    return ManagedAccount(account.user_id, account.username, account.enabled)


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
