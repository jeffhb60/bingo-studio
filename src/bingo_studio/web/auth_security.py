"""Bounded, single-process HTTP authentication security policy."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from threading import BoundedSemaphore, Lock
from urllib.parse import urlsplit

_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
_HEX = re.compile(r"[a-f0-9]{64}")
WINDOW_SECONDS = 60


@dataclass(frozen=True, slots=True)
class AuthHttpSettings:
    """One explicit browser origin; insecure cookies only by loopback opt-in."""

    origin: str = "https://127.0.0.1:8000"
    allow_insecure_loopback: bool = False

    def __post_init__(self) -> None:
        parts = urlsplit(self.origin)
        if (
            parts.scheme not in {"http", "https"}
            or not parts.hostname
            or parts.username is not None
            or parts.password is not None
            or parts.path
            or parts.query
            or parts.fragment
            or self.origin != f"{parts.scheme}://{parts.netloc}"
        ):
            raise ValueError("Configure an exact HTTP(S) origin without a path.")
        # Force validation of malformed or out-of-range ports.
        _ = parts.port
        if parts.scheme == "http" and (
            not self.allow_insecure_loopback
            or parts.hostname not in {"127.0.0.1", "localhost", "::1"}
        ):
            raise ValueError("HTTP authentication requires explicit loopback development mode.")

    @classmethod
    def from_environment(cls) -> AuthHttpSettings:
        return cls(
            os.environ.get("BINGO_AUTH_ORIGIN", "https://127.0.0.1:8000"),
            os.environ.get("BINGO_AUTH_ALLOW_INSECURE_LOOPBACK") == "1",
        )

    @property
    def secure(self) -> bool:
        return self.origin.startswith("https://")

    @property
    def session_cookie(self) -> str:
        return "__Host-bingo_session" if self.secure else "bingo_dev_session"

    @property
    def csrf_cookie(self) -> str:
        return "__Host-bingo_csrf" if self.secure else "bingo_dev_csrf"


def valid_nonce(value: str | None) -> bool:
    return isinstance(value, str) and _TOKEN.fullmatch(value) is not None


class CsrfProtection:
    """Signed double submit: nonce cookie plus HMAC bound to login cookie."""

    def __init__(self) -> None:
        self._key = secrets.token_bytes(32)

    def issue(self, nonce: str, session: str | None) -> str:
        # Never sign arbitrary length cookies or confuse anonymous with a token.
        binding = session if valid_nonce(session) else "anonymous"
        return hmac.new(self._key, f"{nonce}:{binding}".encode("ascii"), hashlib.sha256).hexdigest()

    def verify(self, nonce: str | None, session: str | None, submitted: str | None) -> bool:
        if (
            nonce is None
            or not valid_nonce(nonce)
            or submitted is None
            or not _HEX.fullmatch(submitted)
        ):
            return False
        return hmac.compare_digest(self.issue(nonce, session), submitted)


class AttemptLimiter:
    """Fixed 60-second windows; count attempts, not just failures.

    State is process-local, capped by the global request budget, and expires.
    A separate semaphore caps simultaneous password work.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = Lock()
        self._started = clock()
        self._total = 0
        self._ips: dict[str, int] = {}
        self._subjects: dict[str, int] = {}
        self.crypto_slots = BoundedSemaphore(2)

    def admit(self, ip: str, subject: str) -> bool:
        with self._lock:
            now = self._clock()
            if now - self._started >= WINDOW_SECONDS:
                self._started = now
                self._total = 0
                self._ips.clear()
                self._subjects.clear()
            if (
                self._total >= 60
                or self._ips.get(ip, 0) >= 10
                or self._subjects.get(subject, 0) >= 5
            ):
                return False
            self._total += 1
            self._ips[ip] = self._ips.get(ip, 0) + 1
            self._subjects[subject] = self._subjects.get(subject, 0) + 1
            return True
