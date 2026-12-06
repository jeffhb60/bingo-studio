"""Transport-independent, immutable results of authenticated game use cases.

These are internal application results, not HTTP schemas. They deliberately
exclude credentials, session tokens, snapshots and future call order.
"""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from bingo_studio.domain.games import Call, GameDefinition
from bingo_studio.domain.matrix import MatrixColumn
from bingo_studio.domain.rounds import RoundStatistics, RoundStatus

Command = Literal["draw", "reset"]
MAX_REVISION = 2**63 - 1


@dataclass(frozen=True, slots=True)
class GameVersion:
    definition_id: UUID
    version_id: UUID
    version_number: int
    owner_id: UUID | None
    shared_key: str | None
    definition: GameDefinition
    created_at_us: int


@dataclass(frozen=True, slots=True)
class SessionSummary:
    session_id: UUID
    owner_id: UUID
    version_id: UUID
    revision: int
    created_at_us: int
    updated_at_us: int


@dataclass(frozen=True, slots=True)
class SessionView:
    """Safe internal projection: no round snapshot, shuffled deck or future order."""

    summary: SessionSummary
    round_id: UUID
    round_number: int
    definition: GameDefinition
    status: RoundStatus
    statistics: RoundStatistics
    history: tuple[Call, ...]
    current: Call | None
    previous: Call | None
    matrix: tuple[MatrixColumn, ...]


@dataclass(frozen=True, slots=True)
class CommandOutcome:
    """Historical command result, containing only the call that was just drawn."""

    command: Command
    session_id: UUID
    round_id: UUID
    round_number: int
    revision: int
    statistics: RoundStatistics
    call: Call | None

    def to_data(self) -> dict[str, object]:
        return {
            "schema_version": 1,
            "command": self.command,
            "session_id": str(self.session_id),
            "round_id": str(self.round_id),
            "round_number": self.round_number,
            "revision": self.revision,
            "total": self.statistics.total,
            "drawn": self.statistics.drawn,
            "call": None
            if self.call is None
            else {
                "column": self.call.column,
                "value": self.call.value,
            },
        }
