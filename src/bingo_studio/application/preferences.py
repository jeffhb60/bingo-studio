"""Application use cases for the authenticated account's personal preferences."""

from bingo_studio.application.game_ports import PreferencePort
from bingo_studio.domain.accounts import Preferences
from bingo_studio.domain.games import GameValidationError


def validate_preferences(data: object) -> Preferences:
    """Validate a complete replacement; never accept an owner or extra fields."""
    if not isinstance(data, dict) or set(data) != {
        "site_title",
        "tagline",
        "accent",
        "history_limit",
    }:
        raise GameValidationError("Invalid preferences.")
    title, tagline = data["site_title"], data["tagline"]
    accent, limit = data["accent"], data["history_limit"]
    if (
        not isinstance(title, str)
        or not isinstance(tagline, str)
        or not isinstance(accent, str)
        or type(limit) is not int
    ):
        raise GameValidationError("Invalid preferences.")
    try:
        title.encode("utf-8")
        tagline.encode("utf-8")
        return Preferences(title, tagline, accent, limit)
    except ValueError:
        raise GameValidationError("Invalid preferences.") from None


class PreferenceService:
    """The port derives the owner and commits; updates are full replacements."""

    def __init__(self, port: PreferencePort) -> None:
        self._port = port

    def get_preferences(self, token: str | None) -> Preferences:
        return self._port.get_preferences(token)

    def replace_preferences(self, token: str | None, data: object) -> Preferences:
        return self._port.replace_preferences(token, validate_preferences(data))
