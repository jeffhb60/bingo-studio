"""Owner-scoped game library and append-only definition versions."""

from dataclasses import dataclass
from time import time_ns
from uuid import UUID, uuid4

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased

from bingo_studio.domain.games import GameDefinition, GameValidationError
from bingo_studio.domain.snapshots import serialize_definition
from bingo_studio.domain.standard import standard_bingo
from bingo_studio.infrastructure.db.models import GameDefinitionRow, GameVersionRow
from bingo_studio.infrastructure.db.repository_errors import (
    PersistenceIntegrityError,
    RecordNotFound,
    require_owner,
)

CLASSIC_SHARED_KEY = "classic-bingo"


def utc_now_us() -> int:
    return time_ns() // 1_000


@dataclass(frozen=True, slots=True)
class GameVersion:
    definition_id: UUID
    version_id: UUID
    version_number: int
    owner_id: UUID | None
    shared_key: str | None
    definition: GameDefinition
    created_at_us: int


def _to_version(library: GameDefinitionRow, row: GameVersionRow) -> GameVersion:
    try:
        definition = GameDefinition.from_data(row.definition_data)
    except ValueError:
        raise PersistenceIntegrityError("Stored game definition is invalid.") from None
    if serialize_definition(definition) != row.definition_data:
        raise PersistenceIntegrityError("Stored game definition is not canonical.")
    if library.shared_key == CLASSIC_SHARED_KEY and (
        row.version_number != 1 or definition != standard_bingo()
    ):
        raise PersistenceIntegrityError("Shared classic definition is inconsistent.")
    return GameVersion(
        library.id,
        row.id,
        row.version_number,
        library.owner_id,
        library.shared_key,
        definition,
        row.created_at_us,
    )


class GameDefinitionRepository:
    """Flush changes only; the caller owns commit and rollback."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def _add_version(
        self, library: GameDefinitionRow, definition: GameDefinition, number: int
    ) -> GameVersion:
        if not isinstance(definition, GameDefinition):
            raise GameValidationError("A validated game definition is required.")
        row = GameVersionRow(
            id=uuid4(),
            definition_id=library.id,
            version_number=number,
            definition_data=dict(serialize_definition(definition)),
            created_at_us=utc_now_us(),
        )
        self._db.add(row)
        self._db.flush()
        return _to_version(library, row)

    def create_private(self, owner_id: UUID, definition: GameDefinition) -> GameVersion:
        require_owner(owner_id)
        if not isinstance(definition, GameDefinition):
            raise GameValidationError("A validated game definition is required.")
        library = GameDefinitionRow(id=uuid4(), owner_id=owner_id, created_at_us=utc_now_us())
        self._db.add(library)
        self._db.flush()
        return self._add_version(library, definition, 1)

    def seed_classic(self) -> GameVersion:
        """Trusted bootstrap only. Sequential repeats are idempotent; races fail atomically."""
        library = self._db.scalar(
            select(GameDefinitionRow).where(GameDefinitionRow.shared_key == CLASSIC_SHARED_KEY)
        )
        classic = standard_bingo()
        if library is None:
            library = GameDefinitionRow(
                id=uuid4(), shared_key=CLASSIC_SHARED_KEY, created_at_us=utc_now_us()
            )
            self._db.add(library)
            self._db.flush()
            return self._add_version(library, classic, 1)
        rows = self._db.scalars(
            select(GameVersionRow).where(GameVersionRow.definition_id == library.id)
        ).all()
        if library.owner_id is not None or len(rows) != 1 or rows[0].version_number != 1:
            raise PersistenceIntegrityError("Shared classic library is inconsistent.")
        return _to_version(library, rows[0])

    def get_version(self, owner_id: UUID, version_id: UUID) -> GameVersion:
        require_owner(owner_id)
        result = self._db.execute(
            select(GameDefinitionRow, GameVersionRow)
            .join(GameVersionRow, GameVersionRow.definition_id == GameDefinitionRow.id)
            .where(
                GameVersionRow.id == version_id,
                or_(
                    GameDefinitionRow.owner_id == owner_id,
                    GameDefinitionRow.shared_key == CLASSIC_SHARED_KEY,
                ),
            )
        ).one_or_none()
        if result is None:
            raise RecordNotFound("Game version not found.")
        return _to_version(result[0], result[1])

    def list_latest(self, owner_id: UUID) -> tuple[GameVersion, ...]:
        require_owner(owner_id)
        candidate = aliased(GameVersionRow)
        latest_number = (
            select(func.max(candidate.version_number))
            .where(candidate.definition_id == GameDefinitionRow.id)
            .correlate(GameDefinitionRow)
            .scalar_subquery()
        )
        rows = self._db.execute(
            select(GameDefinitionRow, GameVersionRow)
            .join(GameVersionRow, GameVersionRow.definition_id == GameDefinitionRow.id)
            .where(
                or_(
                    GameDefinitionRow.owner_id == owner_id,
                    GameDefinitionRow.shared_key == CLASSIC_SHARED_KEY,
                ),
                GameVersionRow.version_number == latest_number,
            )
            .order_by(GameDefinitionRow.created_at_us, GameDefinitionRow.id)
        ).all()
        return tuple(_to_version(library, version) for library, version in rows)

    def append_version(
        self, owner_id: UUID, definition_id: UUID, definition: GameDefinition
    ) -> GameVersion:
        require_owner(owner_id)
        library = self._db.scalar(
            select(GameDefinitionRow).where(
                GameDefinitionRow.id == definition_id,
                GameDefinitionRow.owner_id == owner_id,
            )
        )
        if library is None:
            raise RecordNotFound("Game definition not found.")
        latest = self._db.scalar(
            select(func.max(GameVersionRow.version_number)).where(
                GameVersionRow.definition_id == library.id
            )
        )
        if latest is None:
            raise PersistenceIntegrityError("Game library has no definition version.")
        # Unique constraint rejects a concurrent duplicate; retry with a new transaction.
        return self._add_version(library, definition, latest + 1)
