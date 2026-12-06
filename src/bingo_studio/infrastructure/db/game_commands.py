"""Transaction-owning gameplay commands; no future calls in returned receipts."""

import hashlib
import json
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from random import Random
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from bingo_studio.domain.games import Call
from bingo_studio.domain.rounds import RoundStatistics
from bingo_studio.domain.snapshots import serialize_round
from bingo_studio.infrastructure.db.game_repository import utc_now_us
from bingo_studio.infrastructure.db.models import CommandReceiptRow, GameRoundRow, GameSessionRow
from bingo_studio.infrastructure.db.repository_errors import (
    PersistenceIntegrityError,
    RecordNotFound,
    RepositoryError,
    RevisionConflict,
    require_owner,
)
from bingo_studio.infrastructure.db.session_repository import GameSessionRepository, StoredSession

Command = Literal["draw", "reset"]
MAX_REVISION = 2**63 - 1


class RequestConflict(RepositoryError):
    """A request ID was already used for a different command or revision."""


class ConcurrentWriteConflict(RepositoryError):
    """The transaction was rolled back; retry with the same request ID."""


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


def _revision(value: int) -> None:
    if type(value) is not int or not 0 <= value <= MAX_REVISION:
        raise ValueError("Expected revision must be a nonnegative signed 64-bit integer.")


def _uuid(value: UUID) -> None:
    if not isinstance(value, UUID):
        raise ValueError("A UUID is required.")


def _digest(command: Command, expected_revision: int) -> str:
    payload = json.dumps(
        {"schema_version": 1, "command": command, "expected_revision": expected_revision},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("ascii")).hexdigest()


def _lock(db: Session, owner_id: UUID, session_id: UUID) -> None:
    # First database statement: acquire a write lock before any snapshot read.
    # PostgreSQL locks this row; SQLite serializes writers. Do not change revision
    # or timestamps. The lock is released only at transaction commit/rollback.
    locked = db.execute(
        update(GameSessionRow)
        .where(GameSessionRow.id == session_id, GameSessionRow.owner_id == owner_id)
        .values(revision=GameSessionRow.revision)
        .returning(GameSessionRow.id)
    ).scalar_one_or_none()
    if locked is None:
        raise RecordNotFound("Game session not found.")


def _outcome(command: Command, saved: StoredSession, call: Call | None) -> CommandOutcome:
    return CommandOutcome(
        command,
        saved.summary.session_id,
        saved.round_id,
        saved.round_number,
        saved.summary.revision,
        saved.state.statistics,
        call,
    )


def _read_receipt(row: CommandReceiptRow, command: Command, expected: int) -> CommandOutcome:
    if row.command != command or row.expected_revision != expected:
        raise RequestConflict("Request ID was already used for a different command.")
    if row.payload_digest != _digest(command, expected):
        raise PersistenceIntegrityError("Stored command digest is invalid.")
    try:
        data = row.outcome
        raw_call = data["call"]
        call = None if raw_call is None else Call(raw_call["column"], raw_call["value"])
        result = CommandOutcome(
            command,
            UUID(data["session_id"]),
            UUID(data["round_id"]),
            data["round_number"],
            data["revision"],
            RoundStatistics(data["total"], data["drawn"]),
            call,
        )
        _revision(result.revision)
        if (
            type(data["schema_version"]) is not int
            or type(result.round_number) is not int
            or result.round_number < 1
            or result.session_id != row.session_id
            or result.to_data() != data
        ):
            raise ValueError
        if command == "reset":
            valid = (
                call is None and result.statistics.drawn == 0 and result.revision == expected + 1
            )
        elif call is None:
            valid = result.statistics.remaining == 0 and result.revision == expected
        else:
            valid = result.statistics.drawn > 0 and result.revision == expected + 1
        if not valid:
            raise ValueError
        return result
    except (ValueError, TypeError, KeyError, AttributeError, IndexError):
        raise PersistenceIntegrityError("Stored command outcome is invalid.") from None


def _reset(db: Session, saved: StoredSession, rng: Random | None) -> StoredSession:
    summary = saved.summary
    if summary.revision == MAX_REVISION:
        raise RevisionConflict("Session revision limit reached.")
    now = max(utc_now_us(), summary.updated_at_us)
    updated = db.execute(
        update(GameSessionRow)
        .where(
            GameSessionRow.id == summary.session_id,
            GameSessionRow.owner_id == summary.owner_id,
            GameSessionRow.revision == summary.revision,
        )
        .values(revision=summary.revision + 1, updated_at_us=now)
        .returning(GameSessionRow.id)
    ).scalar_one_or_none()
    if updated is None:
        raise RevisionConflict("Session revision changed.")
    state = saved.state.reset(rng=rng)
    db.add(
        GameRoundRow(
            id=uuid4(),
            session_id=summary.session_id,
            round_number=saved.round_number + 1,
            snapshot=dict(serialize_round(state)),
            created_at_us=now,
            updated_at_us=now,
        )
    )
    db.flush()
    return GameSessionRepository(db).get(summary.owner_id, summary.session_id)


def _retryable(error: DBAPIError) -> bool:
    original = error.orig
    if isinstance(original, sqlite3.Error):
        code = getattr(original, "sqlite_errorcode", None)
        return isinstance(code, int) and code & 0xFF in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}
    return getattr(original, "sqlstate", None) in {"40001", "40P01"}


def run_transaction[T](factory: sessionmaker[Session], operation: Callable[[Session], T]) -> T:
    """Commit before returning and classify known retryable database conflicts."""
    try:
        with factory.begin() as db:
            result = operation(db)
        return result
    except DBAPIError as error:
        if _retryable(error):
            raise ConcurrentWriteConflict("Database contention; retry the command.") from None
        raise


class GameCommandOperations:
    """Trusted transaction-bound operations; caller owns commit and authorization."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def draw(
        self, owner_id: UUID, session_id: UUID, expected_revision: int, request_id: UUID
    ) -> CommandOutcome:
        return self._execute("draw", owner_id, session_id, expected_revision, request_id, None)

    def reset(
        self,
        owner_id: UUID,
        session_id: UUID,
        expected_revision: int,
        request_id: UUID,
        *,
        rng: Random | None = None,
    ) -> CommandOutcome:
        # rng is a trusted test seam, not part of any public request payload.
        return self._execute("reset", owner_id, session_id, expected_revision, request_id, rng)

    def _execute(
        self,
        command: Command,
        owner_id: UUID,
        session_id: UUID,
        expected_revision: int,
        request_id: UUID,
        rng: Random | None,
    ) -> CommandOutcome:
        require_owner(owner_id)
        _uuid(session_id)
        _uuid(request_id)
        _revision(expected_revision)

        db = self._db
        _lock(db, owner_id, session_id)
        receipt = db.get(CommandReceiptRow, (session_id, owner_id, request_id))
        if receipt is not None:
            return _read_receipt(receipt, command, expected_revision)
        repository = GameSessionRepository(db)
        saved = repository.get(owner_id, session_id)
        if saved.summary.revision != expected_revision:
            raise RevisionConflict("Session revision changed.")
        call = None
        if command == "draw":
            call, state = saved.state.draw()
            if call is not None:
                if expected_revision == MAX_REVISION:
                    raise RevisionConflict("Session revision limit reached.")
                saved = repository.save_progress(owner_id, session_id, expected_revision, state)
        else:
            saved = _reset(db, saved, rng)
        result = _outcome(command, saved, call)
        db.add(
            CommandReceiptRow(
                session_id=session_id,
                actor_id=owner_id,
                request_id=request_id,
                command=command,
                expected_revision=expected_revision,
                payload_digest=_digest(command, expected_revision),
                outcome=result.to_data(),
                created_at_us=utc_now_us(),
            )
        )
        db.flush()
        return result

    def delete(self, owner_id: UUID, session_id: UUID, expected_revision: int) -> None:
        self.clear_selected(owner_id, {session_id: expected_revision})

    def clear_selected(self, owner_id: UUID, expected_revisions: Mapping[UUID, int]) -> int:
        """Atomically delete the explicitly confirmed session/revision set, not new sessions."""
        require_owner(owner_id)
        targets = tuple(expected_revisions.items())
        for session_id, expected in targets:
            _uuid(session_id)
            _revision(expected)

        db = self._db
        repository = GameSessionRepository(db)
        # Stable lock ordering prevents cycles between overlapping bulk requests.
        for session_id, expected in sorted(targets):
            _lock(db, owner_id, session_id)
            repository.delete(owner_id, session_id, expected)
        return len(targets)


class GameCommands:
    """Trusted host operations only; authenticated callers must use AuthenticatedGames.

    Each operation owns a fresh transaction and returns only after commit. A
    retryable database contention error is surfaced after rollback, not retried
    blindly. Clients must reuse their request ID and payload for draw/reset retries.
    """

    def __init__(self, factory: sessionmaker[Session]) -> None:
        self._factory = factory

    def _transaction[T](self, operation: Callable[[Session], T]) -> T:
        return run_transaction(self._factory, operation)

    def draw(
        self, owner_id: UUID, session_id: UUID, expected_revision: int, request_id: UUID
    ) -> CommandOutcome:
        return self._transaction(
            lambda db: GameCommandOperations(db).draw(
                owner_id, session_id, expected_revision, request_id
            )
        )

    def reset(
        self,
        owner_id: UUID,
        session_id: UUID,
        expected_revision: int,
        request_id: UUID,
        *,
        rng: Random | None = None,
    ) -> CommandOutcome:
        # rng is a trusted test seam, not part of any public request payload.
        return self._transaction(
            lambda db: GameCommandOperations(db).reset(
                owner_id, session_id, expected_revision, request_id, rng=rng
            )
        )

    def delete(self, owner_id: UUID, session_id: UUID, expected_revision: int) -> None:
        self.clear_selected(owner_id, {session_id: expected_revision})

    def clear_selected(self, owner_id: UUID, expected_revisions: Mapping[UUID, int]) -> int:
        return self._transaction(
            lambda db: GameCommandOperations(db).clear_selected(owner_id, expected_revisions)
        )
