"""Account and preference validation, independent of persistence and authentication."""

import re
from dataclasses import dataclass

USERNAME_PATTERN = re.compile(r"[a-z][a-z0-9_.-]{2,39}")
ACCENTS = frozenset({"lime", "sky", "rose", "violet", "amber"})


def normalize_username(username: str) -> str:
    """Preserve the legacy ASCII username policy and case-insensitive identity."""
    if not isinstance(username, str) or not username.strip().isascii():
        raise ValueError("Invalid username.")
    normalized = username.strip().lower()
    if USERNAME_PATTERN.fullmatch(normalized) is None:
        raise ValueError("Username must start with a letter and contain 3–40 ASCII characters.")
    return normalized


def _text(value: str, maximum: int, label: str) -> str:
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= maximum:
        raise ValueError(f"{label} must contain 1 to {maximum} characters.")
    # PostgreSQL text rejects embedded NUL characters; reject them on both engines.
    if "\x00" in value:
        raise ValueError(f"{label} contains an invalid character.")
    return value.strip()


@dataclass(frozen=True, slots=True)
class Preferences:
    site_title: str = "Bingo Studio"
    tagline: str = "Your game night, made simple."
    accent: str = "lime"
    history_limit: int = 5

    def __post_init__(self) -> None:
        object.__setattr__(self, "site_title", _text(self.site_title, 60, "Site title"))
        object.__setattr__(self, "tagline", _text(self.tagline, 140, "Tagline"))
        if not isinstance(self.accent, str) or self.accent not in ACCENTS:
            raise ValueError("Unknown accent.")
        if type(self.history_limit) is not int or not 0 <= self.history_limit <= 50:
            raise ValueError("History limit must be an integer between 0 and 50.")
