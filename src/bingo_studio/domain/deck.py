"""Validated immutable draw decks for any supported game definition."""

from collections import Counter
from dataclasses import dataclass, field
from random import Random, SystemRandom

from bingo_studio.domain.games import Call, GameDefinition, GameValidationError


@dataclass(frozen=True, slots=True)
class DrawDeck:
    """A complete permutation of a definition's positional call pool.

    Deck order is internal state, not a public response or logging payload.
    """

    definition: GameDefinition
    calls: tuple[Call, ...] = field(repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.definition, GameDefinition):
            raise GameValidationError("Deck requires a valid game definition.")
        if not isinstance(self.calls, tuple) or any(
            not isinstance(call, Call) for call in self.calls
        ):
            raise GameValidationError("Deck must contain an immutable tuple of calls.")
        if Counter(self.calls) != Counter(self.definition.call_pool):
            raise GameValidationError("Deck must match the complete game call pool exactly.")

    @classmethod
    def shuffled(cls, definition: GameDefinition, *, rng: Random | None = None) -> "DrawDeck":
        """Shuffle once, using OS randomness unless a test RNG is supplied."""
        if not isinstance(definition, GameDefinition):
            raise GameValidationError("Deck requires a valid game definition.")
        calls = list(definition.call_pool)
        generator = rng if rng is not None else SystemRandom()
        generator.shuffle(calls)
        return cls(definition, tuple(calls))
