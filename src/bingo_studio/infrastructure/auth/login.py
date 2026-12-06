"""Committed credential login and opaque sessions. No public HTTP exposure yet."""

import hashlib
import re
import secrets
from collections.abc import Callable

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, sessionmaker

from bingo_studio.application.auth_contracts import AuthenticatedIdentity, PasswordHasher
from bingo_studio.application.login_contracts import LoginGrant
from bingo_studio.domain.accounts import normalize_username
from bingo_studio.domain.password_policy import encode_candidate, validate_new_password
from bingo_studio.infrastructure.auth.passwords import (
    CURRENT_PROFILE,
    Argon2PasswordHasher,
    validate_encoded_hash,
)
from bingo_studio.infrastructure.db.game_repository import utc_now_us
from bingo_studio.infrastructure.db.models import LoginSessionRow, UserRow
from bingo_studio.infrastructure.db.repository_errors import (
    PersistenceIntegrityError,
    RecordNotFound,
)
from bingo_studio.infrastructure.db.user_repository import UserCredentials, UserRepository

SESSION_LIFETIME_US = 12 * 60 * 60 * 1_000_000
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")


def _digest(token: str | None) -> str | None:
    if not isinstance(token, str) or _TOKEN.fullmatch(token) is None:
        return None
    return hashlib.sha256(token.encode("ascii")).hexdigest()


class AuthenticationService:
    """Trusted composition adapter; returns only after a successful login commit.

    Password work happens outside database transactions. The subsequent first
    statement conditionally updates the account, serializing session issuance
    against future password-change/disable transactions on the same account.
    Rate limits, CSRF and secure cookie transport are required before public
    exposure in subsequent increments.
    """

    def __init__(
        self,
        factory: sessionmaker[Session],
        *,
        hasher: PasswordHasher | None = None,
        clock: Callable[[], int] = utc_now_us,
    ) -> None:
        self._factory = factory
        self._hasher = hasher if hasher is not None else Argon2PasswordHasher()
        self._clock = clock
        # One unpredictable dummy per service instance; never used to grant access.
        self._dummy_hash = self._hasher.hash_password(secrets.token_urlsafe(32))

    def _credentials(self, username: str) -> UserCredentials | None:
        if not isinstance(username, str) or len(username) > 256:
            return None
        try:
            name = normalize_username(username)
        except ValueError:
            return None
        with self._factory() as db:
            repository = UserRepository(db)
            try:
                account = repository.find_by_username(name)
                if account is None or not account.enabled:
                    return None
                credentials = repository.credentials(account.user_id)
                return credentials if credentials.account.enabled else None
            except (PersistenceIntegrityError, RecordNotFound):
                # Corrupt credential storage is not a public account oracle.
                return None

    def login(self, username: str, password: str) -> LoginGrant | None:
        try:
            encode_candidate(password)
        except ValueError:
            return None
        credentials = self._credentials(username)
        if credentials is None:
            self._hasher.verify_password(password, self._dummy_hash)
            return None
        result = self._hasher.verify_password(password, credentials.password_hash)
        if not result.valid:
            return None
        new_hash = result.replacement_hash
        if new_hash is not None and validate_encoded_hash(new_hash) != CURRENT_PROFILE:
            raise PersistenceIntegrityError("Unsupported replacement credential.")
        account = credentials.account
        with self._factory.begin() as db:
            # A write as the first statement avoids SQLite read-to-write upgrades.
            # Compare against the exact verified hash, not only the account UUID.
            locked = db.execute(
                update(UserRow)
                .where(
                    UserRow.id == account.user_id,
                    UserRow.enabled.is_(True),
                    UserRow.username_key == account.username,
                    UserRow.username == account.username,
                    UserRow.password_hash == credentials.password_hash,
                )
                .values(password_hash=credentials.password_hash if new_hash is None else new_hash)
                .returning(UserRow.id)
            ).scalar_one_or_none()
            if locked is None:
                return None
            token = secrets.token_urlsafe(32)
            digest = _digest(token)
            if digest is None:
                raise RuntimeError("Session token generation failed.")
            now = self._clock()
            expires = now + SESSION_LIFETIME_US
            db.add(
                LoginSessionRow(
                    token_digest=digest,
                    user_id=account.user_id,
                    created_at_us=now,
                    expires_at_us=expires,
                )
            )
            db.flush()
            grant = LoginGrant(
                AuthenticatedIdentity(account.user_id, account.username), expires, token
            )
        return grant

    def resolve(self, token: str | None) -> AuthenticatedIdentity | None:
        digest = _digest(token)
        if digest is None:
            return None
        with self._factory() as db:
            row = db.execute(
                select(UserRow.id, UserRow.username, UserRow.username_key)
                .join(LoginSessionRow, LoginSessionRow.user_id == UserRow.id)
                .where(
                    LoginSessionRow.token_digest == digest,
                    LoginSessionRow.expires_at_us > self._clock(),
                    UserRow.enabled.is_(True),
                )
            ).one_or_none()
            if row is None or row.username_key != row.username:
                return None
            try:
                return AuthenticatedIdentity(row.id, row.username)
            except ValueError:
                return None

    def logout(self, token: str | None) -> None:
        digest = _digest(token)
        if digest is None:
            return
        with self._factory.begin() as db:
            db.execute(delete(LoginSessionRow).where(LoginSessionRow.token_digest == digest))

    def change_password(self, token: str | None, current: str, replacement: str) -> bool:
        """Require the active session and current password; revoke every session on success.

        Invalid replacement policy raises ValueError. Invalid authentication returns False.
        Hash work precedes the write transaction; no caller-supplied user ID is accepted.
        """
        validate_new_password(replacement)
        identity = self.resolve(token)
        digest = _digest(token)
        if identity is None or digest is None:
            return False
        credentials = self._credentials(identity.username)
        if credentials is None or credentials.account.user_id != identity.user_id:
            return False
        if not self._hasher.verify_password(current, credentials.password_hash).valid:
            return False
        new_hash = self._hasher.hash_password(replacement)
        with self._factory.begin() as db:
            # Serialize against login, reset and disable; recheck the exact verified hash.
            locked = db.execute(
                update(UserRow)
                .where(
                    UserRow.id == identity.user_id,
                    UserRow.enabled.is_(True),
                    UserRow.username == identity.username,
                    UserRow.username_key == identity.username,
                    UserRow.password_hash == credentials.password_hash,
                )
                .values(password_hash=UserRow.password_hash)
                .returning(UserRow.id)
            ).scalar_one_or_none()
            if locked is None:
                return False
            # Consume this session conditionally, serializing against logout. Expiry
            # is rechecked after password work and the account lock, not just at entry.
            consumed = db.execute(
                delete(LoginSessionRow)
                .where(
                    LoginSessionRow.token_digest == digest,
                    LoginSessionRow.user_id == identity.user_id,
                    LoginSessionRow.expires_at_us > self._clock(),
                )
                .returning(LoginSessionRow.token_digest)
            ).scalar_one_or_none()
            if consumed is None:
                return False
            UserRepository(db).replace_password_hash(identity.user_id, new_hash)
        return True

    def prune_expired(self) -> int:
        """Host-side cleanup; callers do not need to prune before resolving sessions."""
        with self._factory.begin() as db:
            removed = db.scalars(
                delete(LoginSessionRow)
                .where(LoginSessionRow.expires_at_us <= self._clock())
                .returning(LoginSessionRow.token_digest)
            ).all()
        return len(removed)
