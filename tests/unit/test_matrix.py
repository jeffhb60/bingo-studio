from dataclasses import FrozenInstanceError
from random import Random

import pytest

from bingo_studio.domain.deck import DrawDeck
from bingo_studio.domain.games import Call, GameColumn, GameDefinition
from bingo_studio.domain.matrix import build_call_matrix
from bingo_studio.domain.rounds import Round
from bingo_studio.domain.standard import standard_bingo


def test_matrix_tracks_every_cursor_in_definition_order():
    game = standard_bingo()
    state = Round.start(game, rng=Random(42))
    for cursor in range(76):
        matrix = build_call_matrix(state)
        cells = tuple(cell for column in matrix for cell in column.cells)
        assert tuple(column.index for column in matrix) == tuple(range(5))
        assert tuple(column.letter for column in matrix) == tuple("BINGO")
        assert tuple(cell.call for cell in cells) == game.call_pool
        assert sum(cell.drawn for cell in cells) == cursor
        assert {cell.call for cell in cells if cell.drawn} == set(state.history)
        assert [cell.call for cell in cells if cell.latest] == ([state.current] if cursor else [])
        assert all(not cell.latest or cell.drawn for cell in cells)
        _, state = state.draw()


def test_repeated_headings_and_labels_remain_separate():
    game = GameDefinition(
        "Uneven APPLE",
        "APPLE",
        tuple(
            GameColumn(letter, ("Same",) if index != 2 else ("Same", "More"))
            for index, letter in enumerate("APPLE")
        ),
    )
    state = Round(DrawDeck(game, game.call_pool), 2)
    matrix = build_call_matrix(state)
    assert [len(column.cells) for column in matrix] == [1, 1, 2, 1, 1]
    assert matrix[1].cells[0].call == Call(1, "Same")
    assert matrix[1].cells[0].drawn and matrix[1].cells[0].latest
    assert matrix[2].cells[0].call == Call(2, "Same")
    assert not matrix[2].cells[0].drawn and not matrix[2].cells[0].latest


def test_future_order_not_disclosed():
    game = standard_bingo()
    pool = game.call_pool
    left = Round(DrawDeck(game, pool), 2)
    right = Round(DrawDeck(game, pool[:2] + tuple(reversed(pool[2:]))), 2)
    assert left.deck != right.deck
    assert build_call_matrix(left) == build_call_matrix(right)


def test_matrix_is_immutable_and_reset_clears_indicators():
    state = Round.start(standard_bingo(), rng=Random(1))
    _, state = state.draw()
    before = build_call_matrix(state)
    with pytest.raises(FrozenInstanceError):
        before[0].letter = "X"
    with pytest.raises(FrozenInstanceError):
        before[0].cells[0].drawn = True
    after = build_call_matrix(state.reset(rng=Random(2)))
    assert all(not cell.drawn and not cell.latest for column in after for cell in column.cells)
    assert sum(cell.drawn for column in before for cell in column.cells) == 1
