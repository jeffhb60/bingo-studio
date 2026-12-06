"""Read-only call matrix derived from a single immutable round."""

from dataclasses import dataclass

from bingo_studio.domain.games import Call
from bingo_studio.domain.rounds import Round


@dataclass(frozen=True, slots=True)
class MatrixCell:
    """A positional call and its public draw indicators."""

    call: Call
    drawn: bool
    latest: bool


@dataclass(frozen=True, slots=True)
class MatrixColumn:
    index: int
    letter: str
    cells: tuple[MatrixCell, ...]


def build_call_matrix(state: Round) -> tuple[MatrixColumn, ...]:
    """Project the definition in its original order, not the shuffled deck order."""
    drawn = set(state.history)
    latest = state.current
    return tuple(
        MatrixColumn(
            index=index,
            letter=column.letter,
            cells=tuple(
                MatrixCell(call, call in drawn, call == latest)
                for call in (Call(index, value) for value in column.items)
            ),
        )
        for index, column in enumerate(state.definition.columns)
    )
