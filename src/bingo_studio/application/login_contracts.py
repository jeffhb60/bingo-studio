"""Server-only login contracts; raw tokens are secrets, never response JSON."""

from dataclasses import dataclass, field
from typing import Protocol

from bingo_studio.application.auth_contracts import AuthenticatedIdentity


@dataclass(frozen=True, slots=True)
class LoginGrant:
    """A committed login; the transport may deliver its token as a secure cookie."""

    identity: AuthenticatedIdentity
    expires_at_us: int
    token: str = field(repr=False)


class LoginService(Protocol):
    def login(self, username: str, password: str) -> LoginGrant | None: ...

    def resolve(self, token: str | None) -> AuthenticatedIdentity | None: ...

    def logout(self, token: str | None) -> None: ...

    def change_password(self, token: str | None, current: str, replacement: str) -> bool: ...
