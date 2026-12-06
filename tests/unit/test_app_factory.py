from bingo_studio.main import create_app


def test_factory_creates_independent_apps() -> None:
    first = create_app()
    second = create_app()
    assert first is not second
    assert first.title == second.title == "Bingo Studio"
