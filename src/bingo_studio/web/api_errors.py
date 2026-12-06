"""Stable, sanitized versioned API errors and framework exception adapters."""

from enum import StrEnum

from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response


class ErrorCode(StrEnum):
    INVALID_REQUEST = "invalid_request"
    AUTHENTICATION_REQUIRED = "authentication_required"
    ORIGIN_DENIED = "origin_denied"
    CSRF_FAILED = "csrf_failed"
    FORBIDDEN = "forbidden"
    RESOURCE_NOT_FOUND = "resource_not_found"
    METHOD_NOT_ALLOWED = "method_not_allowed"
    REVISION_CONFLICT = "revision_conflict"
    REQUEST_CONFLICT = "request_conflict"
    REQUEST_TOO_LARGE = "request_too_large"
    UNSUPPORTED_MEDIA_TYPE = "unsupported_media_type"
    RATE_LIMITED = "rate_limited"
    DATABASE_CONTENTION = "database_contention"
    SERVICE_UNAVAILABLE = "service_unavailable"
    INTERNAL_ERROR = "internal_error"
    HTTP_ERROR = "http_error"


# Only these static messages leave the API. Never serialize exception details.
_SPECS: dict[ErrorCode, tuple[int, str]] = {
    ErrorCode.INVALID_REQUEST: (400, "Invalid request."),
    ErrorCode.AUTHENTICATION_REQUIRED: (401, "Invalid credentials or session."),
    ErrorCode.ORIGIN_DENIED: (403, "Request origin denied."),
    ErrorCode.CSRF_FAILED: (403, "CSRF validation failed."),
    ErrorCode.FORBIDDEN: (403, "Request forbidden."),
    ErrorCode.RESOURCE_NOT_FOUND: (404, "Resource not found."),
    ErrorCode.METHOD_NOT_ALLOWED: (405, "Method not allowed."),
    ErrorCode.REVISION_CONFLICT: (409, "Session revision conflict."),
    ErrorCode.REQUEST_CONFLICT: (409, "Request ID conflict."),
    ErrorCode.REQUEST_TOO_LARGE: (413, "Request too large."),
    ErrorCode.UNSUPPORTED_MEDIA_TYPE: (415, "Use uncompressed application/json."),
    ErrorCode.RATE_LIMITED: (429, "Too many attempts. Try again later."),
    ErrorCode.DATABASE_CONTENTION: (503, "Database contention; transaction rolled back."),
    ErrorCode.SERVICE_UNAVAILABLE: (503, "Service unavailable."),
    ErrorCode.INTERNAL_ERROR: (500, "Internal server error."),
    ErrorCode.HTTP_ERROR: (500, "Request failed."),
}

# Generic framework failures intentionally cannot claim known contention or a
# specific command conflict. Explicit use cases supply their own typed errors.
_FRAMEWORK_CODES = {
    400: ErrorCode.INVALID_REQUEST,
    401: ErrorCode.AUTHENTICATION_REQUIRED,
    403: ErrorCode.FORBIDDEN,
    404: ErrorCode.RESOURCE_NOT_FOUND,
    405: ErrorCode.METHOD_NOT_ALLOWED,
    413: ErrorCode.REQUEST_TOO_LARGE,
    415: ErrorCode.UNSUPPORTED_MEDIA_TYPE,
    422: ErrorCode.INVALID_REQUEST,
    429: ErrorCode.RATE_LIMITED,
    500: ErrorCode.INTERNAL_ERROR,
    503: ErrorCode.SERVICE_UNAVAILABLE,
}


class ErrorDetail(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    code: ErrorCode
    message: str


class ErrorResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    error: ErrorDetail


class ApiError(HTTPException):
    """An explicitly classified failure with no private data in its message."""

    def __init__(self, code: ErrorCode, *, retry_after: int | None = None) -> None:
        self.code = code
        status, message = _SPECS[code]
        headers = None if retry_after is None else {"Retry-After": str(retry_after)}
        super().__init__(status, message, headers=headers)


def is_api_request(request: Request) -> bool:
    path = request.url.path
    return path == "/api/v1" or path.startswith("/api/v1/")


def error_response(
    code: ErrorCode, *, status: int | None = None, headers: dict[str, str] | None = None
) -> JSONResponse:
    default_status, message = _SPECS[code]
    body = ErrorResponse(error=ErrorDetail(code=code, message=message))
    return JSONResponse(
        status_code=default_status if status is None else status,
        content=body.model_dump(mode="json"),
        headers=headers,
    )


def register_api_errors(app: FastAPI) -> None:
    """Keep non-API framework responses unchanged; never echo API validation input."""

    async def http_error(request: Request, exc: Exception) -> Response:
        assert isinstance(exc, StarletteHTTPException)
        if not is_api_request(request):
            return await http_exception_handler(request, exc)
        if isinstance(exc, ApiError):
            return error_response(exc.code, headers=dict(exc.headers or {}))
        # Framework-generated 405 must retain its Allow header. Do not forward
        # arbitrary exception headers or details from unclassified errors.
        headers = {
            key: value
            for key, value in (exc.headers or {}).items()
            if exc.status_code == 405 and key.lower() == "allow"
        }
        code = _FRAMEWORK_CODES.get(exc.status_code, ErrorCode.HTTP_ERROR)
        status = None if exc.status_code == 422 else exc.status_code
        return error_response(code, status=status, headers=headers)

    async def validation_error(request: Request, exc: Exception) -> Response:
        assert isinstance(exc, RequestValidationError)
        if not is_api_request(request):
            return await request_validation_exception_handler(request, exc)
        return error_response(ErrorCode.INVALID_REQUEST)

    app.add_exception_handler(StarletteHTTPException, http_error)
    app.add_exception_handler(RequestValidationError, validation_error)
