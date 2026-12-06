"""Application use cases for the authenticated game library."""

from uuid import UUID

from bingo_studio.application.game_contracts import GameVersion
from bingo_studio.application.game_ports import GameLibraryPort
from bingo_studio.domain.games import GameDefinition, GameValidationError


def _portable_text(value: str) -> None:
    # JSON persistence must represent the same text on SQLite and PostgreSQL.
    if "\x00" in value:
        raise GameValidationError("Invalid game definition.")
    value.encode("utf-8")


def validate_definition(data: object) -> GameDefinition:
    """Validate decoded definition data, without accepting storage/actor fields.

    The domain owns normalization, positional headings and duplicate detection.
    Transport body and collection-size bounds are introduced in Phase 4D.
    """
    if not isinstance(data, dict) or set(data) not in (
        {"name", "word", "columns"},
        {"name", "word", "columns", "free_center"},
    ):
        raise GameValidationError("Invalid game definition.")
    columns = data["columns"]
    if not isinstance(columns, list) or any(
        not isinstance(column, dict) or set(column) != {"letter", "items"} for column in columns
    ):
        raise GameValidationError("Invalid game definition.")
    try:
        definition = GameDefinition.from_data(data)
        _portable_text(definition.name)
        for column in definition.columns:
            for value in column.items:
                _portable_text(value)
    except ValueError:
        # Domain validation can include private call text. Never echo it here.
        raise GameValidationError("Invalid game definition.") from None
    return definition


def _identifier(value: UUID) -> UUID:
    if not isinstance(value, UUID):
        raise GameValidationError("A UUID is required.")
    return value


class GameLibraryService:
    """Validate input and delegate to one authenticated, committed operation.

    Do not resolve a token in advance or supply a caller-selected actor. The
    port checks authorization and performs work inside its own transaction.
    """

    def __init__(self, port: GameLibraryPort) -> None:
        self._port = port

    def list_games(self, token: str | None) -> tuple[GameVersion, ...]:
        """Latest accessible versions; shared classic first, then name and ID."""
        return tuple(
            sorted(
                self._port.list_games(token),
                key=lambda game: (
                    game.shared_key is None,
                    game.definition.name.casefold(),
                    game.definition_id,
                ),
            )
        )

    def get_game(self, token: str | None, version_id: UUID) -> GameVersion:
        return self._port.get_game(token, _identifier(version_id))

    def create_game(self, token: str | None, data: object) -> GameVersion:
        return self._port.create_game(token, validate_definition(data))

    def revise_game(self, token: str | None, definition_id: UUID, data: object) -> GameVersion:
        return self._port.revise_game(token, _identifier(definition_id), validate_definition(data))
