"""Versioned gameplay HTTP routes using the authenticated application services."""

from collections.abc import Callable
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Request, Response
from starlette.concurrency import run_in_threadpool

from bingo_studio.application.game_errors import (
    ConcurrentWriteConflict,
    RecordNotFound,
    RequestConflict,
    RevisionConflict,
)
from bingo_studio.application.game_library import GameLibraryService
from bingo_studio.application.game_ports import AuthenticatedGamePort
from bingo_studio.application.game_sessions import GameSessionService
from bingo_studio.application.ownership import AuthenticationRequired
from bingo_studio.application.preferences import PreferenceService
from bingo_studio.domain.games import GameValidationError
from bingo_studio.web.api_errors import ApiError, ErrorCode
from bingo_studio.web.browser_security import BrowserSecurity, read_json_body
from bingo_studio.web.game_schemas import (
    MAX_GAME_BODY_BYTES,
    ClearSelectedRequest,
    ClearSelectedResponse,
    CommandRequest,
    CommandResponse,
    CreateSessionRequest,
    DefinitionRequest,
    DeleteSessionRequest,
    GameVersionResponse,
    PreferencesRequest,
    PreferencesResponse,
    RequestModel,
    RequestSchemaError,
    RequestTooLarge,
    SessionResponse,
    SessionSummaryResponse,
    parse_request,
)


def _identifier(value: str) -> UUID:
    try:
        result = UUID(value)
        if str(result) != value:
            raise ValueError
        return result
    except ValueError:
        raise ApiError(ErrorCode.INVALID_REQUEST) from None


async def _parse[T: RequestModel](request: Request, schema: type[T]) -> T:
    body = await read_json_body(request, MAX_GAME_BODY_BYTES)
    try:
        return parse_request(body, schema)
    except RequestTooLarge:
        raise ApiError(ErrorCode.REQUEST_TOO_LARGE) from None
    except RequestSchemaError:
        raise ApiError(ErrorCode.INVALID_REQUEST) from None


def _safe_call[T](operation: Callable[[], T]) -> T:
    # Classify only known outcomes; unknown failures may have ambiguous commit status.
    try:
        return operation()
    except AuthenticationRequired:
        raise ApiError(ErrorCode.AUTHENTICATION_REQUIRED) from None
    except RecordNotFound:
        raise ApiError(ErrorCode.RESOURCE_NOT_FOUND) from None
    except RevisionConflict:
        raise ApiError(ErrorCode.REVISION_CONFLICT) from None
    except RequestConflict:
        raise ApiError(ErrorCode.REQUEST_CONFLICT) from None
    except ConcurrentWriteConflict:
        raise ApiError(ErrorCode.DATABASE_CONTENTION, retry_after=1) from None
    except GameValidationError:
        raise ApiError(ErrorCode.INVALID_REQUEST) from None
    except Exception:
        raise ApiError(ErrorCode.SERVICE_UNAVAILABLE) from None


def _docs(schema: type[RequestModel]) -> dict[str, Any]:
    # Manual request decoding avoids FastAPI buffering or echoing bad inputs.
    # Inline the non-recursive Pydantic definitions for working Swagger bodies.
    root = schema.model_json_schema()
    definitions = root.pop("$defs", {})

    def inline(value: Any) -> Any:
        if isinstance(value, list):
            return [inline(item) for item in value]
        if isinstance(value, dict):
            if "$ref" in value:
                return inline(definitions[value["$ref"].rsplit("/", 1)[-1]])
            return {key: inline(item) for key, item in value.items()}
        return value

    return {
        "parameters": [
            {"name": "X-CSRF-Token", "in": "header", "required": True, "schema": {"type": "string"}}
        ],
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": inline(root)}},
        },
    }


def game_router(security: BrowserSecurity) -> APIRouter:
    router = APIRouter(prefix="/api/v1", tags=["gameplay"])

    def port(request: Request) -> AuthenticatedGamePort:
        result: AuthenticatedGamePort = request.app.state.game_port
        return result

    def library(request: Request) -> GameLibraryService:
        return GameLibraryService(port(request))

    def sessions(request: Request) -> GameSessionService:
        return GameSessionService(port(request))

    def preferences(request: Request) -> PreferenceService:
        return PreferenceService(port(request))

    @router.get("/games")
    def list_games(request: Request) -> list[GameVersionResponse]:
        security.check_target(request)
        return _safe_call(
            lambda: [
                GameVersionResponse.from_version(item)
                for item in library(request).list_games(security.token(request))
            ]
        )

    @router.get("/games/versions/{version_id}")
    def get_game(request: Request, version_id: str) -> GameVersionResponse:
        security.check_target(request)
        identifier = _identifier(version_id)
        return _safe_call(
            lambda: GameVersionResponse.from_version(
                library(request).get_game(security.token(request), identifier)
            )
        )

    @router.post("/games", status_code=201, openapi_extra=_docs(DefinitionRequest))
    async def create_game(request: Request) -> GameVersionResponse:
        security.guard(request)
        data = await _parse(request, DefinitionRequest)
        return await run_in_threadpool(
            _safe_call,
            lambda: GameVersionResponse.from_version(
                library(request).create_game(security.token(request), data.model_dump())
            ),
        )

    @router.post(
        "/games/{definition_id}/versions", status_code=201, openapi_extra=_docs(DefinitionRequest)
    )
    async def revise_game(request: Request, definition_id: str) -> GameVersionResponse:
        security.guard(request)
        identifier = _identifier(definition_id)
        data = await _parse(request, DefinitionRequest)
        return await run_in_threadpool(
            _safe_call,
            lambda: GameVersionResponse.from_version(
                library(request).revise_game(security.token(request), identifier, data.model_dump())
            ),
        )

    @router.get("/sessions")
    def list_sessions(request: Request) -> list[SessionSummaryResponse]:
        security.check_target(request)
        return _safe_call(
            lambda: [
                SessionSummaryResponse.from_summary(item)
                for item in sessions(request).list_sessions(security.token(request))
            ]
        )

    @router.post("/sessions", status_code=201, openapi_extra=_docs(CreateSessionRequest))
    async def create_session(request: Request) -> SessionResponse:
        security.guard(request)
        data = await _parse(request, CreateSessionRequest)
        return await run_in_threadpool(
            _safe_call,
            lambda: SessionResponse.from_view(
                sessions(request).create_session(security.token(request), data.version_id)
            ),
        )

    @router.post("/sessions/clear-selected", openapi_extra=_docs(ClearSelectedRequest))
    async def clear_selected(request: Request) -> ClearSelectedResponse:
        security.guard(request)
        data = await _parse(request, ClearSelectedRequest)
        return await run_in_threadpool(
            _safe_call,
            lambda: ClearSelectedResponse(
                deleted=sessions(request).clear_selected(
                    security.token(request), data.expected_revisions()
                )
            ),
        )

    @router.get("/sessions/{session_id}")
    def get_session(request: Request, session_id: str) -> SessionResponse:
        security.check_target(request)
        identifier = _identifier(session_id)
        return _safe_call(
            lambda: SessionResponse.from_view(
                sessions(request).get_session(security.token(request), identifier)
            )
        )

    @router.post("/sessions/{session_id}/draw", openapi_extra=_docs(CommandRequest))
    async def draw(request: Request, session_id: str) -> CommandResponse:
        security.guard(request)
        identifier = _identifier(session_id)
        data = await _parse(request, CommandRequest)
        return await run_in_threadpool(
            _safe_call,
            lambda: CommandResponse.from_outcome(
                sessions(request).draw(
                    security.token(request), identifier, data.expected_revision, data.request_id
                )
            ),
        )

    @router.post("/sessions/{session_id}/reset", openapi_extra=_docs(CommandRequest))
    async def reset(request: Request, session_id: str) -> CommandResponse:
        security.guard(request)
        identifier = _identifier(session_id)
        data = await _parse(request, CommandRequest)
        return await run_in_threadpool(
            _safe_call,
            lambda: CommandResponse.from_outcome(
                sessions(request).reset(
                    security.token(request), identifier, data.expected_revision, data.request_id
                )
            ),
        )

    @router.delete(
        "/sessions/{session_id}",
        status_code=204,
        response_class=Response,
        openapi_extra=_docs(DeleteSessionRequest),
    )
    async def delete(request: Request, session_id: str) -> Response:
        security.guard(request)
        identifier = _identifier(session_id)
        data = await _parse(request, DeleteSessionRequest)
        await run_in_threadpool(
            _safe_call,
            lambda: sessions(request).delete(
                security.token(request), identifier, data.expected_revision
            ),
        )
        return Response(status_code=204)

    @router.get("/preferences")
    def get_preferences(request: Request) -> PreferencesResponse:
        security.check_target(request)
        return _safe_call(
            lambda: PreferencesResponse.from_preferences(
                preferences(request).get_preferences(security.token(request))
            )
        )

    @router.put("/preferences", openapi_extra=_docs(PreferencesRequest))
    async def replace_preferences(request: Request) -> PreferencesResponse:
        security.guard(request)
        data = await _parse(request, PreferencesRequest)
        return await run_in_threadpool(
            _safe_call,
            lambda: PreferencesResponse.from_preferences(
                preferences(request).replace_preferences(security.token(request), data.model_dump())
            ),
        )

    return router
