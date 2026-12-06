"""Trusted host-only initialization of the shared classic game."""

import argparse
import sys
from collections.abc import Sequence
from typing import NoReturn

from sqlalchemy.exc import SQLAlchemyError

from bingo_studio.application.game_errors import RepositoryError
from bingo_studio.infrastructure.db.connection import (
    create_database_engine,
    create_session_factory,
    database_url,
)
from bingo_studio.infrastructure.db.game_repository import GameDefinitionRepository


class _SafeParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        self.exit(2, "Invalid arguments. Use --help.\n")


def main(argv: Sequence[str] | None = None) -> int:
    parser = _SafeParser(description="Bingo Studio host-only game initialization.")
    parser.add_argument("command", choices=["seed-classic"])
    parser.parse_args(argv)
    try:
        engine = create_database_engine(database_url())
        try:
            factory = create_session_factory(engine)
            with factory.begin() as db:
                classic = GameDefinitionRepository(db).seed_classic()
        finally:
            engine.dispose()
    except (RepositoryError, SQLAlchemyError, ImportError, ValueError):
        print(
            "Classic initialization failed. Check database configuration and migrations.",
            file=sys.stderr,
        )
        return 1
    print(f"Shared classic ready: {classic.version_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
