"""Built-in shared classic 75-number Bingo definition."""

from bingo_studio.domain.games import GameColumn, GameDefinition


def standard_bingo() -> GameDefinition:
    return GameDefinition(
        name="Classic BINGO",
        word="BINGO",
        columns=tuple(
            GameColumn(letter, tuple(str(n) for n in range(index * 15 + 1, index * 15 + 16)))
            for index, letter in enumerate("BINGO")
        ),
        free_center=True,
    )
