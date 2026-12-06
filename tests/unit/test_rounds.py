from dataclasses import FrozenInstanceError
from random import Random

import pytest

from bingo_studio.domain.deck import DrawDeck
from bingo_studio.domain.games import Call, GameColumn, GameDefinition, GameValidationError
from bingo_studio.domain.rounds import Round, RoundStatistics, RoundStatus
from bingo_studio.domain.standard import standard_bingo


def custom_game():
    return GameDefinition(
        "Custom APPLE",
        "APPLE",
        tuple(GameColumn(letter, ("Same", "7")) for letter in "APPLE"),
        free_center=False,
    )


class CountingRandom(Random):
    def __init__(self, seed):
        super().__init__(seed)
        self.shuffle_count = 0

    def shuffle(self, values):
        self.shuffle_count += 1
        super().shuffle(values)


@pytest.mark.parametrize("factory", [standard_bingo, custom_game])
def test_shuffled_deck_is_exact_permutation(factory):
    game = factory()
    deck = DrawDeck.shuffled(game)
    assert len(deck.calls) == game.total_calls
    assert set(deck.calls) == set(game.call_pool)
    assert len(set(deck.calls)) == len(deck.calls)
    assert deck.definition is game


def test_seeded_decks_are_reproducible():
    game = standard_bingo()
    assert DrawDeck.shuffled(game, rng=Random(42)) == DrawDeck.shuffled(game, rng=Random(42))


@pytest.mark.parametrize("kind", ["missing", "extra", "duplicate", "foreign", "list", "not_call"])
def test_invalid_deck_rejected(kind):
    game = standard_bingo()
    pool = game.call_pool
    invalid = {
        "missing": pool[:-1],
        "extra": pool + (pool[0],),
        "duplicate": pool[:-1] + (pool[0],),
        "foreign": pool[:-1] + (Call(4, "not in pool"),),
        "list": list(pool),
        "not_call": pool[:-1] + ("not a call",),
    }[kind]
    with pytest.raises(GameValidationError):
        DrawDeck(game, invalid)


def test_deck_rejects_invalid_definition():
    with pytest.raises(GameValidationError):
        DrawDeck(None, ())
    with pytest.raises(GameValidationError):
        DrawDeck.shuffled(None)


def test_round_initial_state_and_immutability():
    game = standard_bingo()
    state = Round.start(game, rng=Random(1))
    assert state.definition is game
    assert state.status is RoundStatus.READY
    assert state.history == ()
    assert state.current is state.previous is None
    assert state.statistics == RoundStatistics(75, 0)
    assert state.statistics.remaining == 75
    assert state.statistics.completion == 0
    with pytest.raises(FrozenInstanceError):
        state.cursor = 1
    with pytest.raises(FrozenInstanceError):
        state.deck.calls = ()
    assert "calls=" not in repr(state.deck)
    assert "deck=" not in repr(state)


@pytest.mark.parametrize("cursor", [-1, 76, True, 1.0, "1", None])
def test_invalid_round_cursor(cursor):
    with pytest.raises(GameValidationError):
        Round(DrawDeck.shuffled(standard_bingo()), cursor)


def test_round_requires_deck():
    with pytest.raises(GameValidationError):
        Round(None)


@pytest.mark.parametrize("total, drawn", [(0, 0), (5, -1), (5, 6), (True, 0), (5, True), (5, 1.0)])
def test_invalid_statistics(total, drawn):
    with pytest.raises(GameValidationError):
        RoundStatistics(total, drawn)


@pytest.mark.parametrize("factory", [standard_bingo, custom_game])
@pytest.mark.parametrize("seed", [0, 1, 42, 98765])
def test_full_round_lifecycle(factory, seed):
    game = factory()
    rng = CountingRandom(seed)
    state = Round.start(game, rng=rng)
    deck = state.deck
    history = []
    assert rng.shuffle_count == 1
    for index in range(game.total_calls):
        old = state
        call, state = state.draw()
        assert call == deck.calls[index]
        assert call not in history
        history.append(call)
        assert old.cursor == index
        assert state.cursor == index + 1
        assert state.deck is old.deck is deck
        assert old.history == tuple(history[:-1])
        assert state.history == tuple(history)
        assert state.current == call
        assert state.previous == (history[-2] if len(history) > 1 else None)
        assert state.statistics.drawn + state.statistics.remaining == game.total_calls
        assert state.statistics.completion == (index + 1) / game.total_calls
        expected = RoundStatus.EXHAUSTED if index + 1 == game.total_calls else RoundStatus.ACTIVE
        assert state.status is expected
    assert set(history) == set(game.call_pool)
    assert rng.shuffle_count == 1
    for _ in range(3):
        call, unchanged = state.draw()
        assert call is None
        assert unchanged is state
    assert state.statistics.remaining == 0
    assert state.statistics.completion == 1


@pytest.mark.parametrize("draws", [0, 1, 75])
def test_reset_creates_fresh_round(draws):
    rng = CountingRandom(17)
    state = Round.start(standard_bingo(), rng=rng)
    for _ in range(draws):
        _, state = state.draw()
    history = state.history
    fresh = state.reset(rng=rng)
    assert fresh is not state
    assert fresh.deck is not state.deck
    assert fresh.definition is state.definition
    assert fresh.status is RoundStatus.READY
    assert fresh.history == ()
    assert fresh.statistics.remaining == 75
    assert state.history == history
    assert rng.shuffle_count == 2


def test_same_display_label_does_not_collapse_calls():
    game = custom_game()
    state = Round(DrawDeck(game, game.call_pool))
    for _ in range(6):
        _, state = state.draw()
    first, second = state.history[2], state.history[4]
    assert first != second
    assert game.format_call(first) == game.format_call(second) == "P: Same"
