"""Stable operation failures, independent of the persistence implementation.

AuthenticationRequired remains the shared authentication boundary error.
Raw backend errors are not public API responses; transport mapping is Phase 4F.
"""


class RepositoryError(Exception):
    """A persistence operation cannot be completed."""


class RecordNotFound(RepositoryError):
    """An absent or inaccessible record (intentionally indistinguishable)."""


class PersistenceIntegrityError(RepositoryError):
    """Stored records violate the domain or repository contract."""


class RevisionConflict(RepositoryError):
    """The requested change conflicts with the current session revision."""


class RequestConflict(RepositoryError):
    """A request ID was already used for a different command or revision."""


class ConcurrentWriteConflict(RepositoryError):
    """The transaction was rolled back; retry with the same request ID."""
