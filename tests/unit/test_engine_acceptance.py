"""Cross-component acceptance for the Phase 1 domain contract."""

import json
from random import Random

import pytest

from bingo_studio.domain.deck import DrawDeck
from bingo_studio.domain.games import GameColumn, GameDefinition, GameValidationError
from bingo_studio.domain.matrix import build_call_matrix
from bingo_studio.domain.rounds import Round, RoundStatus
from bingo_studio.domain.snapshots import restore_round, serialize_round
from bingo_studio.domain.standard import standard_bingo


@pytest.mark.parametrize("value", [0, 1, "true", None])
def test_direct_definition_rejects_non_boolean_free_center(value):
    game = standard_bingo()
    with pytest.raises(GameValidationError, match="free_center must be a boolean"):
        GameDefinition(game.name, game.word, game.columns, free_center=value)


@pytest.mark.parametrize("seed", [0, 1, 42, 8675309])
def test_custom_game_resume_and_reset_acceptance(seed):
    game = GameDefinition(
        "Uneven APPLE",
        "APPLE",
        tuple(
            GameColumn(letter, ("Same", "Étoile", *map(str, range(index))))
            for index, letter in enumerate("APPLE")
        ),
        free_center=False,
    )
    initial = Round.start(game, rng=Random(seed))
    state = initial
    for _ in range(game.total_calls // 2):
        _, state = state.draw()
    saved = json.dumps(serialize_round(state), ensure_ascii=False)
    restored = restore_round(json.loads(saved))
    assert restored == state
    assert restored.definition.free_center is False
    assert initial.history == ()

    # Two decks with identical drawn prefixes but different future orders
    # must produce identical public matrix projections.
    calls = state.deck.calls
    alternate = Round(
        DrawDeck(game, calls[: state.cursor] + tuple(reversed(calls[state.cursor :]))),
        state.cursor,
    )
    assert alternate.deck != state.deck
    assert build_call_matrix(alternate) == build_call_matrix(restored)

    # Resume both copies and compare every remaining draw in order.
    while state.status is not RoundStatus.EXHAUSTED:
        expected, state = state.draw()
        actual, restored = restored.draw()
        assert expected == actual
        assert restored == state
        cells = [cell for column in build_call_matrix(restored) for cell in column.cells]
        assert sum(cell.drawn for cell in cells) == restored.cursor
        assert [cell.call for cell in cells if cell.latest] == [actual]
        assert restored.statistics.drawn + restored.statistics.remaining == game.total_calls

    assert set(restored.history) == set(game.call_pool)
    assert len(restored.history) == game.total_calls
    assert restored.draw() == (None, restored)
    fresh = restored.reset(rng=Random(seed + 1))
    assert fresh.status is RoundStatus.READY
    assert fresh.definition == game
    assert fresh.history == ()
    assert restored.status is RoundStatus.EXHAUSTED
    assert all(not cell.drawn for column in build_call_matrix(fresh) for cell in column.cells)
