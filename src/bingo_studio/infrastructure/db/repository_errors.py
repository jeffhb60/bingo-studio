"""Safe persistence errors; never include stored private data in messages."""

from uuid import UUID


class RepositoryError(Exception):
    """A persistence operation cannot be completed."""


class RecordNotFound(RepositoryError):
    """An absent or inaccessible record (intentionally indistinguishable)."""


class PersistenceIntegrityError(RepositoryError):
    """Stored records violate the domain or repository contract."""


class RevisionConflict(RepositoryError):
    """The requested change conflicts with the current session revision."""


def require_owner(owner_id: UUID) -> None:
    """Require a trusted caller-supplied identity; this is not authentication."""
    if not isinstance(owner_id, UUID):
        raise ValueError("An owner UUID is required.")
