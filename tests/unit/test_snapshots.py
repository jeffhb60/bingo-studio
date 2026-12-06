import json
from random import Random

import pytest

from bingo_studio.domain.games import GameColumn, GameDefinition
from bingo_studio.domain.matrix import build_call_matrix
from bingo_studio.domain.rounds import Round
from bingo_studio.domain.snapshots import SnapshotValidationError, restore_round, serialize_round
from bingo_studio.domain.standard import standard_bingo


def custom_game():
    return GameDefinition(
        "Custom APPLE",
        "APPLE",
        tuple(GameColumn(letter, ("Same", "7", "Étoile")) for letter in "APPLE"),
        free_center=False,
    )


@pytest.mark.parametrize("factory", [standard_bingo, custom_game])
@pytest.mark.parametrize("seed", [0, 1, 42])
def test_json_round_trip_at_every_cursor(factory, seed):
    state = Round.start(factory(), rng=Random(seed))
    for _ in range(state.definition.total_calls + 1):
        snapshot = serialize_round(state)
        restored = restore_round(json.loads(json.dumps(snapshot)))
        assert restored == state
        assert restored.history == state.history
        assert restored.current == state.current
        assert restored.previous == state.previous
        assert restored.statistics == state.statistics
        assert restored.status == state.status
        assert build_call_matrix(restored) == build_call_matrix(state)
        assert serialize_round(restored) == snapshot
        assert restored.draw() == state.draw()
        _, state = state.draw()


def test_restore_does_not_shuffle(monkeypatch):
    state = Round.start(custom_game(), rng=Random(123))
    _, state = state.draw()
    snapshot = serialize_round(state)

    def fail(*args, **kwargs):
        pytest.fail("Restoring a snapshot must not shuffle the deck")

    monkeypatch.setattr("bingo_studio.domain.deck.DrawDeck.shuffled", fail)
    restored = restore_round(snapshot)
    remaining = state.deck.calls[state.cursor :]
    for expected in remaining:
        actual, restored = restored.draw()
        assert actual == expected
    assert restored.draw() == (None, restored)


def test_snapshot_and_restored_state_do_not_share_mutable_data():
    state = Round.start(custom_game(), rng=Random(9))
    snapshot = serialize_round(state)
    restored = restore_round(snapshot)
    snapshot["definition"]["columns"][0]["items"].clear()
    snapshot["deck"].clear()
    snapshot["cursor"] = 10
    assert restored == state
    assert serialize_round(state)["definition"]["columns"][0]["items"] == ["Same", "7", "Étoile"]
    assert len(serialize_round(state)["deck"]) == 15
    assert serialize_round(state)["cursor"] == 0


@pytest.mark.parametrize("data", [None, [], {}, "snapshot", 123])
def test_invalid_root(data):
    with pytest.raises(SnapshotValidationError):
        restore_round(data)


@pytest.mark.parametrize("field", ["schema_version", "definition", "deck", "cursor"])
def test_required_fields(field):
    snapshot = serialize_round(Round.start(custom_game()))
    del snapshot[field]
    with pytest.raises(SnapshotValidationError):
        restore_round(snapshot)


@pytest.mark.parametrize("version", [0, 2, True, 1.0, "1", None])
def test_unsupported_version(version):
    snapshot = serialize_round(Round.start(custom_game()))
    snapshot["schema_version"] = version
    with pytest.raises(SnapshotValidationError, match="version"):
        restore_round(snapshot)


@pytest.mark.parametrize("cursor", [-1, 16, True, 1.0, "1", None])
def test_invalid_cursor(cursor):
    snapshot = serialize_round(Round.start(custom_game()))
    snapshot["cursor"] = cursor
    with pytest.raises(SnapshotValidationError):
        restore_round(snapshot)


@pytest.mark.parametrize("kind", ["missing", "extra", "duplicate", "foreign", "not_list"])
def test_invalid_deck(kind):
    snapshot = serialize_round(Round.start(custom_game()))
    deck = snapshot["deck"]
    snapshot["deck"] = {
        "missing": deck[:-1],
        "extra": deck + [deck[0]],
        "duplicate": deck[:-1] + [deck[0]],
        "foreign": deck[:-1] + [{"column": 0, "value": "foreign"}],
        "not_list": tuple(deck),
    }[kind]
    with pytest.raises(SnapshotValidationError):
        restore_round(snapshot)


@pytest.mark.parametrize(
    "call",
    [
        None,
        {},
        {"column": 0, "value": "Same", "extra": True},
        {"column": -1, "value": "Same"},
        {"column": 5, "value": "Same"},
        {"column": True, "value": "Same"},
        {"column": 0, "value": 7},
        {"column": 0, "value": " Same "},
        {"column": 0, "value": " "},
    ],
)
def test_malformed_call(call):
    snapshot = serialize_round(Round.start(custom_game()))
    snapshot["deck"][0] = call
    with pytest.raises(SnapshotValidationError):
        restore_round(snapshot)


@pytest.mark.parametrize(
    "kind", ["name", "word", "free_center", "missing_free_center", "column", "item", "extra"]
)
def test_invalid_or_noncanonical_definition(kind):
    snapshot = serialize_round(Round.start(custom_game()))
    definition = snapshot["definition"]
    if kind == "name":
        definition["name"] = " Custom APPLE "
    elif kind == "word":
        definition["word"] = "apple"
    elif kind == "free_center":
        definition["free_center"] = 1
    elif kind == "missing_free_center":
        del definition["free_center"]
    elif kind == "column":
        definition["columns"][0]["letter"] = "B"
    elif kind == "item":
        definition["columns"][0]["items"][1] = 7
    else:
        definition["extra"] = True
    with pytest.raises(SnapshotValidationError):
        restore_round(snapshot)


def test_unknown_root_field_is_rejected():
    snapshot = serialize_round(Round.start(custom_game()))
    snapshot["history"] = []
    with pytest.raises(SnapshotValidationError):
        restore_round(snapshot)


def test_invalid_definition_values_are_not_exposed_in_errors():
    snapshot = serialize_round(Round.start(custom_game()))
    snapshot["definition"]["columns"][0]["items"] = ["private-value", "private-value"]
    with pytest.raises(SnapshotValidationError) as error:
        restore_round(snapshot)
    assert "private-value" not in str(error.value)
