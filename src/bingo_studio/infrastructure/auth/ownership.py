"""Transaction-bound identity and owner-scoped game access; not HTTP transport."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from bingo_studio.application.auth_contracts import AuthenticatedIdentity
from bingo_studio.application.ownership import AuthenticationRequired
from bingo_studio.domain.accounts import Preferences
from bingo_studio.domain.games import Call, GameDefinition
from bingo_studio.domain.matrix import MatrixColumn, build_call_matrix
from bingo_studio.domain.rounds import RoundStatistics, RoundStatus
from bingo_studio.infrastructure.auth.login import _digest
from bingo_studio.infrastructure.db.game_commands import (
    CommandOutcome,
    GameCommandOperations,
    run_transaction,
)
from bingo_studio.infrastructure.db.game_repository import (
    GameDefinitionRepository,
    GameVersion,
    utc_now_us,
)
from bingo_studio.infrastructure.db.models import LoginSessionRow, UserRow
from bingo_studio.infrastructure.db.preference_repository import PreferenceRepository
from bingo_studio.infrastructure.db.session_repository import (
    GameSessionRepository,
    SessionSummary,
    StoredSession,
)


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


def _view(saved: StoredSession) -> SessionView:
    state = saved.state
    return SessionView(
        saved.summary,
        saved.round_id,
        saved.round_number,
        state.definition,
        state.status,
        state.statistics,
        state.history,
        state.current,
        state.previous,
        build_call_matrix(state),
    )


def _authorize(db: Session, token: str | None, clock: Callable[[], int]) -> AuthenticatedIdentity:
    digest = _digest(token)
    if digest is None:
        raise AuthenticationRequired("Authentication required.")
    # First statement is a write. Lock account before session, matching login and
    # lifecycle lock order. SQLite serializes writers; PostgreSQL locks the row.
    owner = (
        select(LoginSessionRow.user_id)
        .where(LoginSessionRow.token_digest == digest)
        .scalar_subquery()
    )
    account = db.execute(
        update(UserRow)
        .where(UserRow.id == owner, UserRow.enabled.is_(True))
        .values(enabled=UserRow.enabled)
        .returning(UserRow.id, UserRow.username, UserRow.username_key)
        .execution_options(synchronize_session=False)
    ).one_or_none()
    if account is None or account.username != account.username_key:
        raise AuthenticationRequired("Authentication required.")
    # Recheck the token after locking its account; the first statement may have
    # observed a token concurrently revoked by logout or an account change.
    expires = db.execute(
        update(LoginSessionRow)
        .where(LoginSessionRow.token_digest == digest, LoginSessionRow.user_id == account.id)
        .values(expires_at_us=LoginSessionRow.expires_at_us)
        .returning(LoginSessionRow.expires_at_us)
    ).scalar_one_or_none()
    if expires is None or expires <= clock():
        raise AuthenticationRequired("Authentication required.")
    try:
        return AuthenticatedIdentity(account.id, account.username)
    except ValueError:
        raise AuthenticationRequired("Authentication required.") from None


class AuthenticatedGames:
    """Private use cases accept a session token, never a caller-supplied owner ID.

    Authorization and work share a short transaction. Account and token locks
    are held until commit, including for reads and receipt replay. Only safe
    projections leave this boundary. Later HTTP adapters must use this facade,
    not the trusted storage primitives, and apply CSRF and rate limiting.
    """

    def __init__(
        self, factory: sessionmaker[Session], *, clock: Callable[[], int] = utc_now_us
    ) -> None:
        self._factory = factory
        self._clock = clock

    def _run[T](self, token: str | None, operation: Callable[[Session, UUID], T]) -> T:
        def work(db: Session) -> T:
            actor = _authorize(db, token, self._clock)
            return operation(db, actor.user_id)

        return run_transaction(self._factory, work)

    def list_games(self, token: str | None) -> tuple[GameVersion, ...]:
        return self._run(token, lambda db, actor: GameDefinitionRepository(db).list_latest(actor))

    def get_game(self, token: str | None, version_id: UUID) -> GameVersion:
        return self._run(
            token, lambda db, actor: GameDefinitionRepository(db).get_version(actor, version_id)
        )

    def create_game(self, token: str | None, definition: GameDefinition) -> GameVersion:
        return self._run(
            token, lambda db, actor: GameDefinitionRepository(db).create_private(actor, definition)
        )

    def revise_game(
        self, token: str | None, definition_id: UUID, definition: GameDefinition
    ) -> GameVersion:
        return self._run(
            token,
            lambda db, actor: GameDefinitionRepository(db).append_version(
                actor, definition_id, definition
            ),
        )

    def create_session(self, token: str | None, version_id: UUID) -> SessionView:
        return self._run(
            token, lambda db, actor: _view(GameSessionRepository(db).create(actor, version_id))
        )

    def get_session(self, token: str | None, session_id: UUID) -> SessionView:
        return self._run(
            token, lambda db, actor: _view(GameSessionRepository(db).get(actor, session_id))
        )

    def list_sessions(self, token: str | None) -> tuple[SessionSummary, ...]:
        return self._run(token, lambda db, actor: GameSessionRepository(db).list_sessions(actor))

    def draw(
        self, token: str | None, session_id: UUID, expected_revision: int, request_id: UUID
    ) -> CommandOutcome:
        return self._run(
            token,
            lambda db, actor: GameCommandOperations(db).draw(
                actor, session_id, expected_revision, request_id
            ),
        )

    def reset(
        self, token: str | None, session_id: UUID, expected_revision: int, request_id: UUID
    ) -> CommandOutcome:
        return self._run(
            token,
            lambda db, actor: GameCommandOperations(db).reset(
                actor, session_id, expected_revision, request_id
            ),
        )

    def delete(self, token: str | None, session_id: UUID, expected_revision: int) -> None:
        self._run(
            token,
            lambda db, actor: GameCommandOperations(db).delete(
                actor, session_id, expected_revision
            ),
        )

    def clear_selected(self, token: str | None, expected_revisions: Mapping[UUID, int]) -> int:
        return self._run(
            token,
            lambda db, actor: GameCommandOperations(db).clear_selected(actor, expected_revisions),
        )

    def get_preferences(self, token: str | None) -> Preferences:
        return self._run(token, lambda db, actor: PreferenceRepository(db).get(actor))

    def replace_preferences(self, token: str | None, preferences: Preferences) -> Preferences:
        return self._run(
            token, lambda db, actor: PreferenceRepository(db).replace(actor, preferences)
        )
