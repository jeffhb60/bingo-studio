"""Versioned internal persistence data; never expose snapshots to clients or logs."""

from typing import TypedDict

from bingo_studio.domain.deck import DrawDeck
from bingo_studio.domain.games import Call, GameDefinition, GameValidationError
from bingo_studio.domain.rounds import Round

SNAPSHOT_VERSION = 1


class SnapshotValidationError(GameValidationError):
    """A stored round cannot be safely restored."""


class ColumnData(TypedDict):
    letter: str
    items: list[str]


class DefinitionData(TypedDict):
    name: str
    word: str
    columns: list[ColumnData]
    free_center: bool


class CallData(TypedDict):
    column: int
    value: str


class RoundSnapshotData(TypedDict):
    schema_version: int
    definition: DefinitionData
    deck: list[CallData]
    cursor: int


def serialize_definition(definition: GameDefinition) -> DefinitionData:
    """Return the canonical detached definition data used in versioned snapshots."""
    return {
        "name": definition.name,
        "word": definition.word,
        "columns": [
            {"letter": column.letter, "items": list(column.items)}
            for column in definition.columns
        ],
        "free_center": definition.free_center,
    }


def serialize_round(state: Round) -> RoundSnapshotData:
    """Return a detached, JSON-compatible internal snapshot, including future calls."""
    return {
        "schema_version": SNAPSHOT_VERSION,
        "definition": serialize_definition(state.definition),
        "deck": [{"column": call.column, "value": call.value} for call in state.deck.calls],
        "cursor": state.cursor,
    }


def _restore_call(data: object) -> Call:
    if not isinstance(data, dict) or set(data) != {"column", "value"}:
        raise SnapshotValidationError("Invalid snapshot call structure.")
    column = data["column"]
    value = data["value"]
    if type(column) is not int or not isinstance(value, str):
        raise SnapshotValidationError("Invalid snapshot call types.")
    call = Call(column, value)
    if call.value != value:
        raise SnapshotValidationError("Snapshot call must be normalized.")
    return call


def restore_round(data: object) -> Round:
    """Restore a canonical v1 snapshot without drawing, normalizing or reshuffling.

    Unknown schema versions and noncanonical data fail closed. The surrounding
    persistence layer is responsible for access control and durable integrity.
    """
    if not isinstance(data, dict) or set(data) != {
        "schema_version",
        "definition",
        "deck",
        "cursor",
    }:
        raise SnapshotValidationError("Invalid round snapshot structure.")
    version = data["schema_version"]
    if type(version) is not int or version != SNAPSHOT_VERSION:
        raise SnapshotValidationError("Unsupported round snapshot version.")
    raw_deck = data["deck"]
    cursor = data["cursor"]
    if not isinstance(raw_deck, list) or type(cursor) is not int:
        raise SnapshotValidationError("Invalid snapshot deck or cursor type.")
    try:
        definition = GameDefinition.from_data(data["definition"])
        if serialize_definition(definition) != data["definition"]:
            raise SnapshotValidationError("Snapshot definition must be canonical.")
        if len(raw_deck) != definition.total_calls:
            raise SnapshotValidationError("Snapshot deck length does not match definition.")
        deck = DrawDeck(definition, tuple(_restore_call(call) for call in raw_deck))
        return Round(deck, cursor)
    except SnapshotValidationError:
        raise
    except ValueError:
        # Domain errors may contain private call values. Do not propagate them.
        raise SnapshotValidationError("Snapshot violates round invariants.") from None
