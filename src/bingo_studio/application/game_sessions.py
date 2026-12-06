"""Application use cases for version-pinned, authenticated gameplay sessions."""

from collections.abc import Mapping
from uuid import UUID

from bingo_studio.application.game_contracts import (
    MAX_REVISION,
    CommandOutcome,
    SessionSummary,
    SessionView,
)
from bingo_studio.application.game_ports import GameSessionPort
from bingo_studio.domain.games import GameValidationError


def _identifier(value: UUID) -> UUID:
    if not isinstance(value, UUID):
        raise GameValidationError("A UUID is required.")
    return value


def _revision(value: int) -> int:
    if type(value) is not int or not 0 <= value <= MAX_REVISION:
        raise GameValidationError("Invalid expected revision.")
    return value


class GameSessionService:
    """Delegate each use case to exactly one authenticated port operation.

    Do not resolve authentication separately, generate request IDs, refresh a
    revision, retry a command, or read a new snapshot after a mutation. The
    port owns authorization, receipt replay, transaction and commit.
    """

    def __init__(self, port: GameSessionPort) -> None:
        self._port = port

    def create_session(self, token: str | None, version_id: UUID) -> SessionView:
        return self._port.create_session(token, _identifier(version_id))

    def get_session(self, token: str | None, session_id: UUID) -> SessionView:
        return self._port.get_session(token, _identifier(session_id))

    def list_sessions(self, token: str | None) -> tuple[SessionSummary, ...]:
        """Most recently updated first, with a deterministic UUID tie-breaker."""
        return tuple(
            sorted(
                self._port.list_sessions(token),
                key=lambda item: (-item.updated_at_us, item.session_id),
            )
        )

    def draw(
        self, token: str | None, session_id: UUID, expected_revision: int, request_id: UUID
    ) -> CommandOutcome:
        return self._port.draw(
            token, _identifier(session_id), _revision(expected_revision), _identifier(request_id)
        )

    def reset(
        self, token: str | None, session_id: UUID, expected_revision: int, request_id: UUID
    ) -> CommandOutcome:
        return self._port.reset(
            token, _identifier(session_id), _revision(expected_revision), _identifier(request_id)
        )

    def delete(self, token: str | None, session_id: UUID, expected_revision: int) -> None:
        self._port.delete(token, _identifier(session_id), _revision(expected_revision))

    def clear_selected(self, token: str | None, expected_revisions: Mapping[UUID, int]) -> int:
        """Clear only the confirmed selection, never dynamically select all sessions."""
        if not isinstance(expected_revisions, Mapping):
            raise GameValidationError("Invalid session selection.")
        targets = {
            _identifier(session_id): _revision(revision)
            for session_id, revision in expected_revisions.items()
        }
        # Even an empty selection must go through the authenticated port.
        return self._port.clear_selected(token, targets)
