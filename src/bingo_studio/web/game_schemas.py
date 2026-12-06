"""Strict gameplay API inputs and explicit, secret-free response projections."""

import json
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    model_validator,
)

from bingo_studio.application.game_contracts import (
    MAX_REVISION,
    CommandOutcome,
    GameVersion,
    SessionSummary,
    SessionView,
)
from bingo_studio.domain.accounts import Preferences
from bingo_studio.domain.games import Call, GameDefinition
from bingo_studio.domain.matrix import MatrixColumn
from bingo_studio.domain.rounds import RoundStatistics, RoundStatus

MAX_GAME_BODY_BYTES = 256 * 1024
MAX_COLUMN_ITEMS = 200
MAX_DELETE_TARGETS = 100
MAX_GAME_NAME = 128
MAX_CALL_VALUE = 128


def _portable(value: str) -> str:
    if not value.strip() or "\x00" in value:
        raise ValueError("Invalid text.")
    value.encode("utf-8")
    return value


def _parse_uuid(value: object) -> UUID:
    if not isinstance(value, str):
        raise ValueError("A canonical UUID string is required.")
    result = UUID(value)
    if str(result) != value:
        raise ValueError("A canonical UUID string is required.")
    return result


RequestUUID = Annotated[UUID, BeforeValidator(_parse_uuid)]
Revision = Annotated[int, Field(ge=0, le=MAX_REVISION)]
Name = Annotated[str, Field(min_length=1, max_length=MAX_GAME_NAME), AfterValidator(_portable)]
ItemText = Annotated[str, Field(min_length=1, max_length=MAX_CALL_VALUE), AfterValidator(_portable)]
ItemNumber = Annotated[int, Field(ge=-(2**63), le=MAX_REVISION)]
Accent = Literal["lime", "sky", "rose", "violet", "amber"]


class RequestSchemaError(ValueError):
    """Malformed JSON or invalid request fields; message contains no submitted data."""


class RequestTooLarge(RequestSchemaError):
    """The raw gameplay JSON body exceeds the configured limit."""


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class ColumnRequest(RequestModel):
    letter: Annotated[str, Field(pattern=r"^[A-Za-z]$", min_length=1, max_length=1)]
    items: Annotated[list[ItemText | ItemNumber], Field(min_length=1, max_length=MAX_COLUMN_ITEMS)]


class DefinitionRequest(RequestModel):
    name: Name
    word: Annotated[str, Field(pattern=r"^[A-Za-z]{5}$", min_length=5, max_length=5)]
    columns: Annotated[list[ColumnRequest], Field(min_length=5, max_length=5)]
    free_center: bool = True


class CreateSessionRequest(RequestModel):
    version_id: RequestUUID


class CommandRequest(RequestModel):
    expected_revision: Revision
    request_id: RequestUUID


class DeleteSessionRequest(RequestModel):
    expected_revision: Revision


class DeleteTarget(RequestModel):
    session_id: RequestUUID
    expected_revision: Revision


class ClearSelectedRequest(RequestModel):
    targets: Annotated[list[DeleteTarget], Field(max_length=MAX_DELETE_TARGETS)]

    @model_validator(mode="after")
    def unique_targets(self) -> Self:
        if len({target.session_id for target in self.targets}) != len(self.targets):
            raise ValueError("Duplicate session selection.")
        return self

    def expected_revisions(self) -> dict[UUID, int]:
        # Callers use the validated request immediately, not a mutated copy.
        return {target.session_id: target.expected_revision for target in self.targets}


class PreferencesRequest(RequestModel):
    site_title: Annotated[str, Field(min_length=1, max_length=60), AfterValidator(_portable)]
    tagline: Annotated[str, Field(min_length=1, max_length=140), AfterValidator(_portable)]
    accent: Accent
    history_limit: Annotated[int, Field(ge=0, le=50)]


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key.")
        result[key] = value
    return result


def _invalid_constant(value: str) -> object:
    raise ValueError("Invalid JSON constant.")


def parse_request[T: RequestModel](body: bytes, schema: type[T]) -> T:
    """Decode bounded UTF-8 JSON and suppress all input-bearing validation details.

    The HTTP adapter must also bound the body *while streaming*, before calling
    this function. Domain semantics (e.g. matching headings and unique values)
    remain in the application service. Do not log Pydantic errors or input bodies.
    """
    if len(body) > MAX_GAME_BODY_BYTES:
        raise RequestTooLarge("Request too large.")
    try:
        data = json.loads(
            body.decode("utf-8"), object_pairs_hook=_unique_object, parse_constant=_invalid_constant
        )
        return schema.model_validate(data)
    except (ValueError, RecursionError):
        raise RequestSchemaError("Invalid request.") from None


class ResponseModel(BaseModel):
    # Never use from_attributes/model_dump on an internal persistence object.
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class ColumnResponse(ResponseModel):
    letter: str
    items: tuple[str, ...]


class DefinitionResponse(ResponseModel):
    name: str
    word: str
    columns: tuple[ColumnResponse, ...]
    free_center: bool

    @classmethod
    def from_definition(cls, value: GameDefinition) -> Self:
        return cls(
            name=value.name,
            word=value.word,
            columns=tuple(
                ColumnResponse(letter=column.letter, items=column.items) for column in value.columns
            ),
            free_center=value.free_center,
        )


class GameVersionResponse(ResponseModel):
    definition_id: UUID
    version_id: UUID
    version_number: int
    shared: bool
    definition: DefinitionResponse
    created_at_us: int

    @classmethod
    def from_version(cls, value: GameVersion) -> Self:
        return cls(
            definition_id=value.definition_id,
            version_id=value.version_id,
            version_number=value.version_number,
            shared=value.shared_key is not None,
            definition=DefinitionResponse.from_definition(value.definition),
            created_at_us=value.created_at_us,
        )


class CallResponse(ResponseModel):
    column: int
    value: str

    @classmethod
    def from_call(cls, value: Call) -> Self:
        return cls(column=value.column, value=value.value)


def _optional_call(value: Call | None) -> CallResponse | None:
    return None if value is None else CallResponse.from_call(value)


class StatisticsResponse(ResponseModel):
    total: int
    drawn: int
    remaining: int
    completion: float

    @classmethod
    def from_statistics(cls, value: RoundStatistics) -> Self:
        return cls(
            total=value.total,
            drawn=value.drawn,
            remaining=value.remaining,
            completion=value.completion,
        )


class SessionSummaryResponse(ResponseModel):
    session_id: UUID
    version_id: UUID
    revision: int
    created_at_us: int
    updated_at_us: int

    @classmethod
    def from_summary(cls, value: SessionSummary) -> Self:
        return cls(
            session_id=value.session_id,
            version_id=value.version_id,
            revision=value.revision,
            created_at_us=value.created_at_us,
            updated_at_us=value.updated_at_us,
        )


class MatrixCellResponse(ResponseModel):
    call: CallResponse
    drawn: bool
    latest: bool


class MatrixColumnResponse(ResponseModel):
    index: int
    letter: str
    cells: tuple[MatrixCellResponse, ...]

    @classmethod
    def from_column(cls, value: MatrixColumn) -> Self:
        return cls(
            index=value.index,
            letter=value.letter,
            cells=tuple(
                MatrixCellResponse(
                    call=CallResponse.from_call(cell.call), drawn=cell.drawn, latest=cell.latest
                )
                for cell in value.cells
            ),
        )


class SessionResponse(ResponseModel):
    summary: SessionSummaryResponse
    round_id: UUID
    round_number: int
    definition: DefinitionResponse
    status: RoundStatus
    statistics: StatisticsResponse
    history: tuple[CallResponse, ...]
    current: CallResponse | None
    previous: CallResponse | None
    matrix: tuple[MatrixColumnResponse, ...]

    @classmethod
    def from_view(cls, value: SessionView) -> Self:
        return cls(
            summary=SessionSummaryResponse.from_summary(value.summary),
            round_id=value.round_id,
            round_number=value.round_number,
            definition=DefinitionResponse.from_definition(value.definition),
            status=value.status,
            statistics=StatisticsResponse.from_statistics(value.statistics),
            history=tuple(CallResponse.from_call(call) for call in value.history),
            current=_optional_call(value.current),
            previous=_optional_call(value.previous),
            matrix=tuple(MatrixColumnResponse.from_column(column) for column in value.matrix),
        )


class CommandResponse(ResponseModel):
    command: Literal["draw", "reset"]
    session_id: UUID
    round_id: UUID
    round_number: int
    revision: int
    statistics: StatisticsResponse
    call: CallResponse | None

    @classmethod
    def from_outcome(cls, value: CommandOutcome) -> Self:
        return cls(
            command=value.command,
            session_id=value.session_id,
            round_id=value.round_id,
            round_number=value.round_number,
            revision=value.revision,
            statistics=StatisticsResponse.from_statistics(value.statistics),
            call=_optional_call(value.call),
        )


class PreferencesResponse(ResponseModel):
    site_title: str
    tagline: str
    accent: str
    history_limit: int

    @classmethod
    def from_preferences(cls, value: Preferences) -> Self:
        return cls(
            site_title=value.site_title,
            tagline=value.tagline,
            accent=value.accent,
            history_limit=value.history_limit,
        )


class ClearSelectedResponse(ResponseModel):
    deleted: int
