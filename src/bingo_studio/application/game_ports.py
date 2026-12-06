"""Application-owned ports for committed, authenticated private operations.

Each operation must derive identity from the supplied opaque token and check
it in the same transaction as the operation. No caller-selected actor ID,
pre-authorized identity, raw repository session or future draw order is exposed.
An inaccessible resource is indistinguishable from an absent resource. Mutations
return only after commit; draw/reset preserve revision and receipt semantics.
"""

from abc import abstractmethod
from collections.abc import Mapping
from typing import Protocol
from uuid import UUID

from bingo_studio.application.game_contracts import (
    CommandOutcome,
    GameVersion,
    SessionSummary,
    SessionView,
)
from bingo_studio.domain.accounts import Preferences
from bingo_studio.domain.games import GameDefinition


class GameLibraryPort(Protocol):
    """Private definitions and the read-only shared classic definition."""

    @abstractmethod
    def list_games(self, token: str | None) -> tuple[GameVersion, ...]: ...

    @abstractmethod
    def get_game(self, token: str | None, version_id: UUID) -> GameVersion: ...

    @abstractmethod
    def create_game(self, token: str | None, definition: GameDefinition) -> GameVersion: ...

    @abstractmethod
    def revise_game(
        self, token: str | None, definition_id: UUID, definition: GameDefinition
    ) -> GameVersion: ...


class GameSessionPort(Protocol):
    """Version-pinned sessions, safe views and atomic revision-checked commands."""

    @abstractmethod
    def create_session(self, token: str | None, version_id: UUID) -> SessionView: ...

    @abstractmethod
    def get_session(self, token: str | None, session_id: UUID) -> SessionView: ...

    @abstractmethod
    def list_sessions(self, token: str | None) -> tuple[SessionSummary, ...]: ...

    @abstractmethod
    def draw(
        self, token: str | None, session_id: UUID, expected_revision: int, request_id: UUID
    ) -> CommandOutcome: ...

    @abstractmethod
    def reset(
        self, token: str | None, session_id: UUID, expected_revision: int, request_id: UUID
    ) -> CommandOutcome: ...

    @abstractmethod
    def delete(self, token: str | None, session_id: UUID, expected_revision: int) -> None: ...

    @abstractmethod
    def clear_selected(self, token: str | None, expected_revisions: Mapping[UUID, int]) -> int: ...


class PreferencePort(Protocol):
    """Preferences of the authenticated account only."""

    @abstractmethod
    def get_preferences(self, token: str | None) -> Preferences: ...

    @abstractmethod
    def replace_preferences(self, token: str | None, preferences: Preferences) -> Preferences: ...


class AuthenticatedGamePort(GameLibraryPort, GameSessionPort, PreferencePort, Protocol):
    """Aggregate port; narrower consumers should depend on the relevant sub-port."""
