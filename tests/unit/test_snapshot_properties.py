"""Property-based restoration for varied game definitions and draw positions."""

import json
from random import Random
from string import ascii_uppercase

from hypothesis import given
from hypothesis import strategies as st

from bingo_studio.domain.games import GameColumn, GameDefinition
from bingo_studio.domain.matrix import build_call_matrix
from bingo_studio.domain.rounds import Round
from bingo_studio.domain.snapshots import restore_round, serialize_round


@st.composite
def games_and_cursors(draw):
    word = draw(st.text(alphabet=ascii_uppercase, min_size=5, max_size=5))
    item = st.one_of(st.integers().map(str), st.sampled_from(["Pear", "Étoile", "Same"]))
    items = st.lists(item, min_size=1, max_size=8, unique_by=str.casefold)
    columns = tuple(GameColumn(letter, tuple(draw(items))) for letter in word)
    game = GameDefinition("Generated", word, columns, free_center=draw(st.booleans()))
    cursor = draw(st.integers(min_value=0, max_value=game.total_calls))
    return game, cursor


@given(case=games_and_cursors(), seed=st.integers())
def test_generated_snapshot_preserves_exact_future(case, seed):
    game, cursor = case
    state = Round.start(game, rng=Random(seed))
    for _ in range(cursor):
        _, state = state.draw()
    restored = restore_round(json.loads(json.dumps(serialize_round(state))))
    assert restored == state
    assert build_call_matrix(restored) == build_call_matrix(state)
    for _ in range(game.total_calls - cursor):
        expected, state = state.draw()
        actual, restored = restored.draw()
        assert actual == expected
        assert restored == state
    assert restored.draw() == (None, restored)
    assert len(restored.history) == len(set(restored.history)) == game.total_calls
