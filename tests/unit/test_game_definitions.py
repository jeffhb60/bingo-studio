from dataclasses import FrozenInstanceError

import pytest

from bingo_studio.domain.games import Call, GameColumn, GameDefinition, GameValidationError
from bingo_studio.domain.standard import standard_bingo


def custom_data():
    return {
        "name": "  Friday APPLE ",
        "word": "apple",
        "columns": [
            {"letter": "a", "items": ["  Art  ", 7]},
            {"letter": "p", "items": ["Pear"]},
            {"letter": "P", "items": ["Pear"]},
            {"letter": "l", "items": ["Light", "Leaf", "Love"]},
            {"letter": "e", "items": ["Earth"]},
        ],
    }


def test_standard_definition():
    game = standard_bingo()
    assert game.word == "BINGO"
    assert game.free_center is True
    assert game.total_calls == 75
    assert len(game.call_pool) == len(set(game.call_pool)) == 75
    for index, column in enumerate(game.columns):
        assert column.letter == game.word[index]
        assert column.items == tuple(str(n) for n in range(index * 15 + 1, index * 15 + 16))
    assert game.format_call(Call(0, "7")) == "B-7"
    assert game.format_call(Call(4, "75")) == "O-75"


def test_normalization_and_positional_identity():
    game = GameDefinition.from_data(custom_data())
    assert game.name == "Friday APPLE"
    assert game.word == "APPLE"
    assert game.free_center is True
    assert game.columns[0].items == ("Art", "7")
    assert game.total_calls == 8
    assert game.call_pool[2:4] == (Call(1, "Pear"), Call(2, "Pear"))
    assert game.call_pool[2] != game.call_pool[3]
    assert game.format_call(Call(1, "Pear")) == "P: Pear"
    assert game.format_call(Call(2, "Pear")) == "P: Pear"


def test_free_center_is_metadata():
    data = custom_data()
    data["free_center"] = False
    game = GameDefinition.from_data(data)
    assert game.free_center is False
    assert game.call_pool == GameDefinition.from_data(custom_data()).call_pool


def test_definition_does_not_retain_mutable_input():
    data = custom_data()
    game = GameDefinition.from_data(data)
    data["columns"][0]["items"].clear()
    assert game.columns[0].items == ("Art", "7")
    with pytest.raises(FrozenInstanceError):
        game.name = "Other"
    with pytest.raises(FrozenInstanceError):
        game.columns[0].items = ()


@pytest.mark.parametrize("value", [None, [], "BINGO", 5])
def test_non_object_definition_rejected(value):
    with pytest.raises(GameValidationError):
        GameDefinition.from_data(value)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("name", " "),
        ("name", 123),
        ("word", "BING"),
        ("word", "BINGOO"),
        ("word", "BIN6O"),
        ("word", "BÍNGO"),
        ("word", " APPLE "),
        ("word", None),
        ("free_center", 1),
        ("free_center", "true"),
        ("columns", []),
        ("columns", {}),
    ],
)
def test_invalid_definition_fields(field, value):
    data = custom_data()
    data[field] = value
    with pytest.raises(GameValidationError):
        GameDefinition.from_data(data)


@pytest.mark.parametrize(
    "items",
    [[], {}, "Art", [""], ["   "], [True], [False], [None], [1.5], ["Art", " art "], [7, "7"]],
)
def test_invalid_column_items(items):
    data = custom_data()
    data["columns"][0]["items"] = items
    with pytest.raises(GameValidationError):
        GameDefinition.from_data(data)


def test_unicode_casefold_duplicates_rejected():
    with pytest.raises(GameValidationError):
        GameColumn("A", ("Straße", "STRASSE"))


@pytest.mark.parametrize("column", [None, "A", {"letter": "B", "items": ["Art"]}])
def test_invalid_columns(column):
    data = custom_data()
    data["columns"][0] = column
    with pytest.raises(GameValidationError):
        GameDefinition.from_data(data)


def test_direct_constructor_validation():
    game = standard_bingo()
    with pytest.raises(GameValidationError):
        GameDefinition("", game.word, game.columns)
    with pytest.raises(GameValidationError):
        GameDefinition(game.name, game.word, game.columns[:4])
    with pytest.raises(GameValidationError):
        GameDefinition(game.name, game.word, tuple(reversed(game.columns)))
    with pytest.raises(GameValidationError):
        GameColumn("AA", ("Art",))


@pytest.mark.parametrize("column", [-1, 5, True, 1.5, "0"])
def test_invalid_call_position(column):
    with pytest.raises(GameValidationError):
        Call(column, "Art")


def test_invalid_call_value_and_nonmember():
    with pytest.raises(GameValidationError):
        Call(0, " ")
    with pytest.raises(GameValidationError):
        standard_bingo().format_call(Call(0, "16"))
