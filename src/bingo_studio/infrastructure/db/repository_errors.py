"""Safe persistence errors; never include stored private data in messages."""

from uuid import UUID

from bingo_studio.application.game_errors import (
    PersistenceIntegrityError as PersistenceIntegrityError,
)
from bingo_studio.application.game_errors import (
    RecordNotFound as RecordNotFound,
)
from bingo_studio.application.game_errors import (
    RepositoryError as RepositoryError,
)
from bingo_studio.application.game_errors import (
    RevisionConflict as RevisionConflict,
)


def require_owner(owner_id: UUID) -> None:
    """Require a trusted caller-supplied identity; this is not authentication."""
    if not isinstance(owner_id, UUID):
        raise ValueError("An owner UUID is required.")
