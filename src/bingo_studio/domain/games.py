"""Immutable, framework-independent game definitions and call identities."""

from dataclasses import dataclass


class GameValidationError(ValueError):
    """A game definition or call violates a domain invariant."""


def _nonblank(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise GameValidationError(f"{field} must be a nonempty string.")
    return value.strip()


def _heading(value: object, length: int, field: str) -> str:
    if (
        not isinstance(value, str)
        or len(value) != length
        or not value.isascii()
        or not value.isalpha()
    ):
        raise GameValidationError(f"{field} must contain exactly {length} ASCII letter(s).")
    return value.upper()


def _call_value(value: object) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise GameValidationError("Call values must be strings or integers, not booleans.")
    return _nonblank(str(value), "Call value")


def _items(values: object) -> tuple[str, ...]:
    if not isinstance(values, (tuple, list)) or not values:
        raise GameValidationError("A column must contain at least one item.")
    normalized: list[str] = []
    seen: set[str] = set()
    for raw in values:
        value = _call_value(raw)
        key = value.casefold()
        if key in seen:
            raise GameValidationError(f"Duplicate column item: {value!r}.")
        seen.add(key)
        normalized.append(value)
    return tuple(normalized)


@dataclass(frozen=True, slots=True)
class GameColumn:
    letter: str
    items: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "letter", _heading(self.letter, 1, "Column letter"))
        object.__setattr__(self, "items", _items(self.items))

    @classmethod
    def from_data(cls, data: object) -> "GameColumn":
        """Normalize a JSON-compatible column without retaining mutable input."""
        if not isinstance(data, dict):
            raise GameValidationError("Each column must be an object.")
        raw_items = data.get("items")
        if not isinstance(raw_items, list):
            raise GameValidationError("Column items must be a JSON array.")
        return cls(_heading(data.get("letter"), 1, "Column letter"), _items(raw_items))


@dataclass(frozen=True, slots=True)
class Call:
    """Position and value identify a call; heading text is not its identity."""

    column: int
    value: str

    def __post_init__(self) -> None:
        if type(self.column) is not int or not 0 <= self.column < 5:
            raise GameValidationError("Call column must be an integer between 0 and 4.")
        object.__setattr__(self, "value", _call_value(self.value))


@dataclass(frozen=True, slots=True)
class GameDefinition:
    name: str
    word: str
    columns: tuple[GameColumn, ...]
    free_center: bool = True

    def __post_init__(self) -> None:
        name = _nonblank(self.name, "Game name")
        word = _heading(self.word, 5, "Game word")
        if not isinstance(self.free_center, bool):
            raise GameValidationError("free_center must be a boolean.")
        if not isinstance(self.columns, tuple) or len(self.columns) != 5:
            raise GameValidationError("A game must contain exactly five columns.")
        for index, column in enumerate(self.columns):
            if not isinstance(column, GameColumn) or column.letter != word[index]:
                raise GameValidationError(f"Column {index + 1} must match {word[index]!r}.")
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "word", word)

    @classmethod
    def from_data(cls, data: object) -> "GameDefinition":
        """Validate a decoded legacy-compatible game object."""
        if not isinstance(data, dict):
            raise GameValidationError("Game definition must be an object.")
        columns = data.get("columns")
        if not isinstance(columns, list) or len(columns) != 5:
            raise GameValidationError("A game must contain exactly five columns.")
        free_center = data.get("free_center", True)
        if not isinstance(free_center, bool):
            raise GameValidationError("free_center must be a boolean.")
        return cls(
            name=_nonblank(data.get("name"), "Game name"),
            word=_heading(data.get("word"), 5, "Game word"),
            columns=tuple(GameColumn.from_data(column) for column in columns),
            free_center=free_center,
        )

    @property
    def call_pool(self) -> tuple[Call, ...]:
        return tuple(
            Call(index, value)
            for index, column in enumerate(self.columns)
            for value in column.items
        )

    @property
    def total_calls(self) -> int:
        return sum(len(column.items) for column in self.columns)

    def format_call(self, call: Call) -> str:
        """Render a member of this definition using the legacy display format."""
        column = self.columns[call.column]
        if call.value not in column.items:
            raise GameValidationError("Call is not part of this game definition.")
        separator = "-" if call.value.isdecimal() else ": "
        return f"{column.letter}{separator}{call.value}"
