"""Host-side account administration: python -m bingo_studio.cli.accounts."""

import argparse
import getpass
import sys
import warnings
from collections.abc import Sequence
from typing import NoReturn

from sqlalchemy.exc import SQLAlchemyError

from bingo_studio.application.account_admin import (
    AccountAdministration,
    AccountAlreadyExists,
    AccountNotFound,
    AccountStorageError,
)
from bingo_studio.application.auth_contracts import PasswordHashError
from bingo_studio.domain.accounts import normalize_username
from bingo_studio.domain.password_policy import validate_new_password
from bingo_studio.infrastructure.auth.passwords import Argon2PasswordHasher
from bingo_studio.infrastructure.db.account_admin_store import DatabaseAccountAdminStore
from bingo_studio.infrastructure.db.connection import (
    create_database_engine,
    create_session_factory,
    database_url,
)


class PasswordEntryError(Exception):
    """Secure interactive password entry was not completed."""


def _prompt_password() -> str:
    # Never fall back to visible password input or read redirected stdin.
    if not sys.stdin.isatty():
        raise PasswordEntryError("Password entry requires an interactive terminal.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("Password: ")
            confirmation = getpass.getpass("Confirm password: ")
    except (getpass.GetPassWarning, EOFError, KeyboardInterrupt, OSError):
        raise PasswordEntryError("Secure password entry cancelled or unavailable.") from None
    if password != confirmation:
        raise PasswordEntryError("Passwords do not match.")
    return password


class AccountInputError(Exception):
    """A safe, actionable error for trusted interactive administration."""


def _validated_username(username: str) -> str:
    try:
        return normalize_username(username)
    except ValueError:
        raise AccountInputError(
            "Invalid username. Use 3-40 ASCII characters, starting with a letter."
        ) from None


def _validated_password() -> str:
    password = _prompt_password()
    try:
        validate_new_password(password)
    except ValueError:
        raise AccountInputError(
            "Password must contain 15-128 characters and be valid Unicode."
        ) from None
    return password


class _SafeParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # argparse can include arbitrary command-line values in its default error.
        # Do not echo them, even when someone incorrectly passes a password.
        self.print_usage(sys.stderr)
        self.exit(2, "Invalid arguments. Use --help; enter passwords only at the prompt.\n")


def _parser() -> argparse.ArgumentParser:
    parser = _SafeParser(description="Bingo Studio host-only account administration.")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create", help="Create an account using a hidden password prompt.")
    create.add_argument("username", help="ASCII username (3–40 characters).")
    commands.add_parser("list", help="List account identifiers, usernames and status.")
    reset = commands.add_parser("reset-password", help="Reset password and revoke sessions.")
    reset.add_argument("username", help="Account username.")
    disable = commands.add_parser("disable", help="Disable account and revoke sessions.")
    disable.add_argument("username", help="Account username.")
    enable = commands.add_parser("enable", help="Enable account and revoke any old sessions.")
    enable.add_argument("username", help="Account username.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        engine = create_database_engine(database_url())
        try:
            admin = AccountAdministration(
                DatabaseAccountAdminStore(create_session_factory(engine)), Argon2PasswordHasher()
            )
            if args.command == "create":
                username = _validated_username(args.username)
                account = admin.create(username, _validated_password())
                print(f"Created account: {account.username} ({account.user_id})")
            elif args.command == "reset-password":
                username = _validated_username(args.username)
                account = admin.reset_password(username, _validated_password())
                print(f"Password reset: {account.username}. All login sessions revoked.")
            elif args.command in {"disable", "enable"}:
                username = _validated_username(args.username)
                account = admin.set_enabled(username, args.command == "enable")
                status = "Enabled" if account.enabled else "Disabled"
                print(f"{status} account: {account.username}. All login sessions revoked.")
            else:
                accounts = admin.list_accounts()
                if not accounts:
                    print("No accounts found.")
                else:
                    for account in accounts:
                        status = "enabled" if account.enabled else "disabled"
                        print(f"{account.username}\t{status}\t{account.user_id}")
        finally:
            engine.dispose()
    except (PasswordEntryError, AccountInputError) as error:
        print(str(error), file=sys.stderr)
        return 1
    except AccountAlreadyExists:
        print("Username is already in use.", file=sys.stderr)
        return 1
    except AccountNotFound:
        print("Account not found.", file=sys.stderr)
        return 1
    except (AccountStorageError, PasswordHashError, SQLAlchemyError, ImportError, ValueError):
        # Never print SQL parameters, backend exception text, hashes or URLs.
        print(
            "Account operation failed. Check database configuration and migrations.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
