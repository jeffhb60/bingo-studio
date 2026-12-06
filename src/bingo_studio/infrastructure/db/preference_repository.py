"""Owner-scoped preferences. The caller must supply a trusted actor UUID."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from bingo_studio.domain.accounts import Preferences
from bingo_studio.infrastructure.db.models import UserPreferenceRow, UserRow
from bingo_studio.infrastructure.db.repository_errors import (
    PersistenceIntegrityError,
    RecordNotFound,
    require_owner,
)


def _preferences(row: UserPreferenceRow) -> Preferences:
    try:
        value = Preferences(row.site_title, row.tagline, row.accent, row.history_limit)
    except ValueError:
        raise PersistenceIntegrityError("Stored preferences are invalid.") from None
    if (value.site_title, value.tagline) != (row.site_title, row.tagline):
        raise PersistenceIntegrityError("Stored preferences are not canonical.")
    return value


class PreferenceRepository:
    """One preference record per owner; no independent commit or authentication."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def _find(self, owner_id: UUID) -> UserPreferenceRow:
        require_owner(owner_id)
        row = self._db.scalar(
            select(UserPreferenceRow)
            .where(UserPreferenceRow.user_id == owner_id)
            .execution_options(populate_existing=True)
        )
        if row is None:
            if self._db.get(UserRow, owner_id) is not None:
                raise PersistenceIntegrityError("User preferences are missing.")
            raise RecordNotFound("User preferences not found.")
        return row

    def get(self, owner_id: UUID) -> Preferences:
        return _preferences(self._find(owner_id))

    def replace(self, owner_id: UUID, preferences: Preferences) -> Preferences:
        if not isinstance(preferences, Preferences):
            raise ValueError("Validated preferences are required.")
        row = self._find(owner_id)
        _preferences(row)
        row.site_title = preferences.site_title
        row.tagline = preferences.tagline
        row.accent = preferences.accent
        row.history_limit = preferences.history_limit
        self._db.flush()
        return _preferences(row)
