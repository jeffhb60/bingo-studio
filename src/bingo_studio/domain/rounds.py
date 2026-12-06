"""Pure domain round transitions and derived public progress."""

from dataclasses import dataclass, field, replace
from enum import StrEnum
from random import Random

from bingo_studio.domain.deck import DrawDeck
from bingo_studio.domain.games import Call, GameDefinition, GameValidationError


class RoundStatus(StrEnum):
    READY = "ready"
    ACTIVE = "active"
    EXHAUSTED = "exhausted"


@dataclass(frozen=True, slots=True)
class RoundStatistics:
    """Derived counters, with no future draw information."""

    total: int
    drawn: int

    def __post_init__(self) -> None:
        if (
            type(self.total) is not int
            or type(self.drawn) is not int
            or self.total <= 0
            or not 0 <= self.drawn <= self.total
        ):
            raise GameValidationError("Invalid round statistics.")

    @property
    def remaining(self) -> int:
        return self.total - self.drawn

    @property
    def completion(self) -> float:
        """Fraction in [0, 1]; presentation decides how to round percentages."""
        return self.drawn / self.total


@dataclass(frozen=True, slots=True)
class Round:
    """Immutable round state; callers must retain the returned next state.

    Concurrency, session identity and atomic persistence belong to later layers.
    """

    deck: DrawDeck = field(repr=False)
    cursor: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.deck, DrawDeck):
            raise GameValidationError("Round requires a validated deck.")
        if type(self.cursor) is not int or not 0 <= self.cursor <= len(self.deck.calls):
            raise GameValidationError("Round cursor must be within the deck bounds.")

    @classmethod
    def start(cls, definition: GameDefinition, *, rng: Random | None = None) -> "Round":
        return cls(DrawDeck.shuffled(definition, rng=rng))

    @property
    def definition(self) -> GameDefinition:
        return self.deck.definition

    @property
    def status(self) -> RoundStatus:
        if self.cursor == 0:
            return RoundStatus.READY
        if self.cursor == len(self.deck.calls):
            return RoundStatus.EXHAUSTED
        return RoundStatus.ACTIVE

    @property
    def statistics(self) -> RoundStatistics:
        return RoundStatistics(total=len(self.deck.calls), drawn=self.cursor)

    @property
    def history(self) -> tuple[Call, ...]:
        return self.deck.calls[: self.cursor]

    @property
    def current(self) -> Call | None:
        return self.deck.calls[self.cursor - 1] if self.cursor else None

    @property
    def previous(self) -> Call | None:
        return self.deck.calls[self.cursor - 2] if self.cursor >= 2 else None

    def draw(self) -> tuple[Call | None, "Round"]:
        """Return the next call and new state; exhaustion is a no-op."""
        if self.status is RoundStatus.EXHAUSTED:
            return None, self
        return self.deck.calls[self.cursor], replace(self, cursor=self.cursor + 1)

    def reset(self, *, rng: Random | None = None) -> "Round":
        """Create a fresh shuffled round without modifying the previous round."""
        return Round.start(self.definition, rng=rng)
