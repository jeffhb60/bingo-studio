"""Generated games exercise the same invariants across varying column sizes."""

from random import Random
from string import ascii_uppercase

from hypothesis import given, strategies

from bingo_studio.domain.games import GameColumn, GameDefinition
from bingo_studio.domain.rounds import Round, RoundStatus


@strategies.composite
def definitions(draw):
    word = draw(strategies.text(alphabet=ascii_uppercase, min_size=5, max_size=5))
    values = strategies.lists(strategies.integers(), min_size=1, max_size=12, unique=True)
    columns = tuple(GameColumn(letter, tuple(str(n) for n in draw(values))) for letter in word)
    return GameDefinition("Generated", word, columns, free_center=draw(strategies.booleans()))


@given(game=definitions(), seed=strategies.integers())
def test_generated_rounds_draw_every_call_exactly_once(game, seed):
    state = Round.start(game, rng=Random(seed))
    seen = set()
    for drawn in range(1, game.total_calls + 1):
        prior = state
        call, state = state.draw()
        assert call is not None
        assert call not in seen
        seen.add(call)
        assert state.history == prior.history + (call,)
        assert state.statistics.drawn == drawn
        assert state.statistics.remaining == game.total_calls - drawn
        assert state.current == call
        assert state.previous == prior.current
    assert seen == set(game.call_pool)
    assert state.status is RoundStatus.EXHAUSTED
    assert state.draw() == (None, state)
