"""SQLSTATE classification only; actual PostgreSQL transactions are tested in CI."""

import pytest
from sqlalchemy.exc import DBAPIError

from bingo_studio.infrastructure.db.game_commands import _retryable


@pytest.mark.parametrize("sqlstate,expected", [("40001", True), ("40P01", True), ("23505", False)])
def test_postgresql_retryable_sqlstates(sqlstate, expected):
    class DriverError(Exception):
        pass

    original = DriverError("simulated driver error")
    original.sqlstate = sqlstate
    error = DBAPIError(None, None, original, hide_parameters=True)
    assert _retryable(error) is expected
