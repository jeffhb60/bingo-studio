"""Private, version-pinned game sessions and exact round checkpoints."""

from dataclasses import dataclass, field
from random import Random
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, aliased, undefer

from bingo_studio.domain.rounds import Round
from bingo_studio.domain.snapshots import restore_round, serialize_round
from bingo_studio.infrastructure.db.game_repository import GameDefinitionRepository, utc_now_us
from bingo_studio.infrastructure.db.models import GameRoundRow, GameSessionRow
from bingo_studio.infrastructure.db.repository_errors import (
    PersistenceIntegrityError,
    RecordNotFound,
    RevisionConflict,
    require_owner,
)


@dataclass(frozen=True, slots=True)
class SessionSummary:
    session_id: UUID
    owner_id: UUID
    version_id: UUID
    revision: int
    created_at_us: int
    updated_at_us: int


@dataclass(frozen=True, slots=True)
class StoredSession:
    """Internal only: state includes the future deck order."""

    summary: SessionSummary
    round_id: UUID
    round_number: int
    state: Round = field(repr=False)


def _summary(row: GameSessionRow) -> SessionSummary:
    return SessionSummary(
        row.id, row.owner_id, row.version_id, row.revision, row.created_at_us, row.updated_at_us
    )


def _validate_revision(revision: int) -> None:
    if type(revision) is not int or revision < 0:
        raise ValueError("Expected revision must be a nonnegative integer.")


class GameSessionRepository:
    """Trusted storage primitives; not a public command or authentication service.

    Use a short-lived transaction, rollback on errors, and return success only
    after commit. Phase 2G adds command receipts, reset and concurrent retry tests.
    """

    def __init__(self, db: Session) -> None:
        self._db = db
        self._games = GameDefinitionRepository(db)

    def create(
        self, owner_id: UUID, version_id: UUID, *, rng: Random | None = None
    ) -> StoredSession:
        version = self._games.get_version(owner_id, version_id)
        state = Round.start(version.definition, rng=rng)
        now = utc_now_us()
        row = GameSessionRow(
            id=uuid4(),
            owner_id=owner_id,
            version_id=version_id,
            revision=0,
            created_at_us=now,
            updated_at_us=now,
        )
        self._db.add(row)
        self._db.flush()
        round_row = GameRoundRow(
            id=uuid4(),
            session_id=row.id,
            round_number=1,
            snapshot=dict(serialize_round(state)),
            created_at_us=now,
            updated_at_us=now,
        )
        self._db.add(round_row)
        self._db.flush()
        return StoredSession(_summary(row), round_row.id, 1, state)

    def _find(self, owner_id: UUID, session_id: UUID) -> GameSessionRow:
        require_owner(owner_id)
        row = self._db.scalar(
            select(GameSessionRow)
            .where(
                GameSessionRow.id == session_id,
                GameSessionRow.owner_id == owner_id,
            )
            .execution_options(populate_existing=True)
        )
        if row is None:
            raise RecordNotFound("Game session not found.")
        return row

    def get(self, owner_id: UUID, session_id: UUID) -> StoredSession:
        require_owner(owner_id)
        candidate = aliased(GameRoundRow)
        latest = (
            select(func.max(candidate.round_number))
            .where(candidate.session_id == GameSessionRow.id)
            .correlate(GameSessionRow)
            .scalar_subquery()
        )
        result = self._db.execute(
            select(GameSessionRow, GameRoundRow)
            .outerjoin(
                GameRoundRow,
                (GameRoundRow.session_id == GameSessionRow.id)
                & (GameRoundRow.round_number == latest),
            )
            .where(GameSessionRow.id == session_id, GameSessionRow.owner_id == owner_id)
            .options(undefer(GameRoundRow.snapshot))
            .execution_options(populate_existing=True)
        ).one_or_none()
        if result is None:
            raise RecordNotFound("Game session not found.")
        row, round_row = result
        try:
            version = self._games.get_version(owner_id, row.version_id)
        except RecordNotFound:
            raise PersistenceIntegrityError("Session version is unavailable.") from None
        if round_row is None:
            raise PersistenceIntegrityError("Session has no active round.")
        try:
            state = restore_round(round_row.snapshot)
        except ValueError:
            raise PersistenceIntegrityError("Stored round is invalid.") from None
        if state.definition != version.definition:
            raise PersistenceIntegrityError("Round does not match its pinned game version.")
        return StoredSession(_summary(row), round_row.id, round_row.round_number, state)

    def list_sessions(self, owner_id: UUID) -> tuple[SessionSummary, ...]:
        require_owner(owner_id)
        rows = self._db.scalars(
            select(GameSessionRow)
            .where(GameSessionRow.owner_id == owner_id)
            .order_by(GameSessionRow.updated_at_us.desc(), GameSessionRow.id)
        ).all()
        return tuple(_summary(row) for row in rows)

    def save_progress(
        self, owner_id: UUID, session_id: UUID, expected_revision: int, state: Round
    ) -> StoredSession:
        """Checkpoint a trusted forward-only state; no command replay semantics yet."""
        _validate_revision(expected_revision)
        saved = self.get(owner_id, session_id)
        if saved.summary.revision != expected_revision:
            raise RevisionConflict("Session revision changed.")
        if not isinstance(state, Round) or state.deck != saved.state.deck:
            raise ValueError("Checkpoint must preserve the original deck.")
        if state.cursor < saved.state.cursor:
            raise ValueError("Checkpoint cannot rewind the active round.")
        if state.cursor == saved.state.cursor:
            return saved
        now = max(utc_now_us(), saved.summary.updated_at_us)
        changed = self._db.execute(
            update(GameSessionRow)
            .where(
                GameSessionRow.id == session_id,
                GameSessionRow.owner_id == owner_id,
                GameSessionRow.revision == expected_revision,
            )
            .values(revision=expected_revision + 1, updated_at_us=now)
            .returning(GameSessionRow.id)
        ).scalar_one_or_none()
        if changed is None:
            raise RevisionConflict("Session revision changed.")
        # Same transaction as the compare-and-swap; a rollback undoes both updates.
        updated_round = self._db.execute(
            update(GameRoundRow)
            .where(
                GameRoundRow.id == saved.round_id,
                GameRoundRow.session_id == session_id,
            )
            .values(snapshot=dict(serialize_round(state)), updated_at_us=now)
            .returning(GameRoundRow.id)
        ).scalar_one_or_none()
        if updated_round is None:
            raise PersistenceIntegrityError("Active round disappeared during checkpoint.")
        self._db.flush()
        return self.get(owner_id, session_id)

    def delete(self, owner_id: UUID, session_id: UUID, expected_revision: int) -> None:
        _validate_revision(expected_revision)
        row = self._find(owner_id, session_id)
        if row.revision != expected_revision:
            raise RevisionConflict("Session revision changed.")
        deleted = self._db.execute(
            delete(GameSessionRow)
            .where(
                GameSessionRow.id == session_id,
                GameSessionRow.owner_id == owner_id,
                GameSessionRow.revision == expected_revision,
            )
            .returning(GameSessionRow.id)
        ).scalar_one_or_none()
        if deleted is None:
            raise RevisionConflict("Session revision changed.")
        self._db.flush()
