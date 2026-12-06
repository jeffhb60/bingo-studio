"""OpenAPI metadata for the existing browser API; no runtime auth bypasses."""

from collections import defaultdict
from copy import deepcopy
from typing import Any

from fastapi import FastAPI

from bingo_studio.web.api_errors import ApiError, ErrorCode, ErrorResponse
from bingo_studio.web.auth_security import AuthHttpSettings

_VERSION = "00000000-0000-4000-8000-000000000001"
_DEFINITION = "00000000-0000-4000-8000-000000000002"
_SESSION = "00000000-0000-4000-8000-000000000003"
_ROUND = "00000000-0000-4000-8000-000000000004"
_REQUEST = "00000000-0000-4000-8000-000000000005"
_NEXT_ROUND = "00000000-0000-4000-8000-000000000006"
_USER = "00000000-0000-4000-8000-000000000007"
_TIME = 1_800_000_000_000_000
_GAME = {
    "name": "Five-call demonstration",
    "word": "BINGO",
    "columns": [
        {"letter": letter, "items": [str(value)]}
        for letter, value in zip("BINGO", (1, 16, 31, 46, 61), strict=True)
    ],
    "free_center": True,
}
_GAME_VERSION = {
    "definition_id": _DEFINITION,
    "version_id": _VERSION,
    "version_number": 1,
    "shared": False,
    "definition": _GAME,
    "created_at_us": _TIME,
}
_SUMMARY = {
    "session_id": _SESSION,
    "version_id": _VERSION,
    "revision": 0,
    "created_at_us": _TIME,
    "updated_at_us": _TIME,
}
_PREFS = {
    "site_title": "Bingo Studio",
    "tagline": "Your game night, made simple.",
    "accent": "lime",
    "history_limit": 5,
}
_READY = {"total": 5, "drawn": 0, "remaining": 5, "completion": 0.0}
_CALL = {"column": 0, "value": "1"}
_SESSION_VIEW = {
    "summary": _SUMMARY,
    "round_id": _ROUND,
    "round_number": 1,
    "definition": _GAME,
    "status": "ready",
    "statistics": _READY,
    "history": [],
    "current": None,
    "previous": None,
    "matrix": [
        {
            "index": index,
            "letter": letter,
            "cells": [
                {"call": {"column": index, "value": str(value)}, "drawn": False, "latest": False}
            ],
        }
        for index, (letter, value) in enumerate(zip("BINGO", (1, 16, 31, 46, 61), strict=True))
    ],
}
_DRAW = {
    "command": "draw",
    "session_id": _SESSION,
    "round_id": _ROUND,
    "round_number": 1,
    "revision": 1,
    "statistics": {"total": 5, "drawn": 1, "remaining": 4, "completion": 0.2},
    "call": _CALL,
}
_RESET = {
    **_DRAW,
    "command": "reset",
    "round_id": _NEXT_ROUND,
    "round_number": 2,
    "revision": 2,
    "statistics": _READY,
    "call": None,
}
_IDENTITY = {"user_id": _USER, "username": "demo"}

# Each entry documents the actual existing route. Examples are fictitious and
# independent; copy IDs/revisions from live responses before executing requests.
_OPERATIONS: dict[tuple[str, str], tuple[str, Any, Any]] = {
    ("get", "/auth/csrf"): (
        "Get a proof for the current browser state. May set the HttpOnly nonce cookie. "
        "Refresh after login, logout, password change or server restart.",
        None,
        {"csrf_token": "0" * 64},
    ),
    ("post", "/auth/login"): (
        "Authenticate a provisioned account. Sets a new HttpOnly session cookie; "
        "the browser manages cookies. Obtain a fresh proof after success.",
        {"username": "demo", "password": "<disposable-password>"},
        _IDENTITY,
    ),
    ("get", "/auth/me"): ("Return the current authenticated identity.", None, _IDENTITY),
    ("post", "/auth/logout"): (
        "Revoke the supplied session if present and clear browser cookies. "
        "A valid proof is required even when no live session remains.",
        {},
        {"status": "ok"},
    ),
    ("post", "/auth/password"): (
        "Verify the current password and replace it with a valid 15–128 character password. "
        "Success revokes all account sessions and clears cookies; log in again.",
        {"current_password": "<disposable-password>", "new_password": "<new-disposable-password>"},
        {"status": "ok"},
    ),
    ("get", "/games"): (
        "List latest accessible versions, shared classic first, then name and ID. "
        "The list is currently unpaginated.",
        None,
        [_GAME_VERSION],
    ),
    ("post", "/games"): (
        "Create a private definition. Exactly five matching ASCII headings; repeated letters "
        "are allowed. Each column has 1–200 distinct normalized items. Not retry-idempotent.",
        _GAME,
        _GAME_VERSION,
    ),
    ("get", "/games/versions/{version_id}"): (
        "Retrieve an accessible immutable version, including an older pinned version.",
        None,
        _GAME_VERSION,
    ),
    ("post", "/games/{definition_id}/versions"): (
        "Append a private definition version. Shared classic cannot be revised. Existing "
        "sessions retain their pinned version. Reconcile before repeating an ambiguous write.",
        {**_GAME, "name": "Revised demonstration"},
        {
            **_GAME_VERSION,
            "version_id": "00000000-0000-4000-8000-000000000008",
            "version_number": 2,
            "definition": {**_GAME, "name": "Revised demonstration"},
        },
    ),
    ("get", "/sessions"): (
        "List saved session summaries, most recently updated first. Currently unpaginated.",
        None,
        [_SUMMARY],
    ),
    ("post", "/sessions"): (
        "Start a private session pinned to an accessible game version. The server shuffles "
        "and persists its deck; future order is never returned. Not retry-idempotent.",
        {"version_id": _VERSION},
        _SESSION_VIEW,
    ),
    ("get", "/sessions/{session_id}"): (
        "Resume or inspect the current committed round, including drawn history and the "
        "definition-order matrix. No future draw order is exposed.",
        None,
        _SESSION_VIEW,
    ),
    ("post", "/sessions/{session_id}/draw"): (
        "Draw one call using the expected revision and a client-generated request UUID. "
        "Exact replay returns the original receipt, even after later draws. Exhaustion is a no-op. "
        "GET the session to refresh the current matrix and history.",
        {"expected_revision": 0, "request_id": _REQUEST},
        _DRAW,
    ),
    ("post", "/sessions/{session_id}/reset"): (
        "Start a fresh round with a new shuffled deck. Require deliberate confirmation in the "
        "client. Exact replay returns the original receipt; use a new UUID for a new command.",
        {"expected_revision": 1, "request_id": "00000000-0000-4000-8000-000000000009"},
        _RESET,
    ),
    ("delete", "/sessions/{session_id}"): (
        "Delete the selected session at its expected revision. Success has no response body. "
        "The deleted session's receipts are removed; reconcile before repeating "
        "an ambiguous write.",
        {"expected_revision": 0},
        None,
    ),
    ("post", "/sessions/clear-selected"): (
        "Atomically delete up to 100 explicitly confirmed sessions and revisions. Any missing, "
        "foreign or stale target aborts the entire selection; an empty selection is a no-op.",
        {"targets": [{"session_id": _SESSION, "expected_revision": 0}]},
        {"deleted": 1},
    ),
    ("get", "/preferences"): ("Read the authenticated account's preferences.", None, _PREFS),
    ("put", "/preferences"): (
        "Replace all four preferences. Last writer wins; history_limit changes presentation "
        "only, not stored draw history.",
        _PREFS,
        _PREFS,
    ),
}


def _codes(method: str, path: str) -> list[ErrorCode]:
    codes = [ErrorCode.ORIGIN_DENIED, ErrorCode.INTERNAL_ERROR]
    unsafe = method != "get"
    if unsafe:
        codes.extend(
            (
                ErrorCode.CSRF_FAILED,
                ErrorCode.INVALID_REQUEST,
                ErrorCode.REQUEST_TOO_LARGE,
                ErrorCode.UNSUPPORTED_MEDIA_TYPE,
            )
        )
    if path.startswith("/auth/"):
        if path != "/auth/csrf":
            codes.append(ErrorCode.SERVICE_UNAVAILABLE)
        if path in {"/auth/login", "/auth/me", "/auth/password"}:
            codes.append(ErrorCode.AUTHENTICATION_REQUIRED)
        if path in {"/auth/login", "/auth/password"}:
            codes.append(ErrorCode.RATE_LIMITED)
    else:
        codes.extend(
            (
                ErrorCode.AUTHENTICATION_REQUIRED,
                ErrorCode.SERVICE_UNAVAILABLE,
                ErrorCode.DATABASE_CONTENTION,
                ErrorCode.INVALID_REQUEST,
            )
        )
        if (
            "{" in path
            or path == "/sessions/clear-selected"
            or (path == "/sessions" and method == "post")
        ):
            codes.append(ErrorCode.RESOURCE_NOT_FOUND)
        if path.endswith(("/draw", "/reset")):
            codes.extend((ErrorCode.REVISION_CONFLICT, ErrorCode.REQUEST_CONFLICT))
        elif method == "delete" or path == "/sessions/clear-selected":
            codes.append(ErrorCode.REVISION_CONFLICT)
    return list(dict.fromkeys(codes))


def _error_responses(codes: list[ErrorCode]) -> dict[str, Any]:
    groups: dict[int, list[ErrorCode]] = defaultdict(list)
    for code in codes:
        groups[ApiError(code).status_code].append(code)
    responses: dict[str, Any] = {}
    for status, group in sorted(groups.items()):
        response: dict[str, Any] = {
            "description": "; ".join(str(ApiError(code).detail) for code in group),
            "content": {
                "application/json": {
                    "schema": {"$ref": "#/components/schemas/ErrorResponse"},
                    "examples": {
                        code.value: {
                            "value": {
                                "error": {
                                    "code": code.value,
                                    "message": ApiError(code).detail,
                                }
                            }
                        }
                        for code in group
                    },
                }
            },
        }
        if ErrorCode.RATE_LIMITED in group or ErrorCode.DATABASE_CONTENTION in group:
            response["headers"] = {
                "Retry-After": {
                    "description": "Seconds to wait; present for throttling or known rollback only.",
                    "schema": {"type": "integer"},
                }
            }
        responses[str(status)] = response
    return responses


def install_api_documentation(app: FastAPI, settings: AuthHttpSettings) -> None:
    """Enrich generated OpenAPI once per app, leaving routing and guards unchanged."""
    generate = app.openapi
    cached: dict[str, Any] | None = None

    def documented_openapi() -> dict[str, Any]:
        nonlocal cached
        if cached is not None:
            return cached
        document = generate()
        document["info"]["description"] = (
            "Development browser API. Use the exact configured origin; no cross-origin access. "
            "The browser sends HttpOnly cookies automatically; do not paste session tokens into "
            "Swagger Authorize. Get /api/v1/auth/csrf before unsafe requests and supply "
            "X-CSRF-Token; refresh after login/logout/password change or restart. "
            "Unsafe requests require the exact Origin and uncompressed application/json. "
            "Authentication bodies are capped at 4 KiB; gameplay at 256 KiB. "
            "Examples use fictitious IDs and credentials; replace them with "
            "disposable live values. "
            "API errors use error.code and error.message, including framework 404/405 "
            "(405 includes Allow); invalid inputs return 400 rather than 422. "
            "For draw/reset retry the identical request ID and revision; on revision conflict "
            "refresh and require a new deliberate action. Reconcile ambiguous "
            "non-idempotent writes. "
            "Local development only; do not expose Swagger or use production credentials."
        )
        components = document.setdefault("components", {})
        schemas = components.setdefault("schemas", {})
        error_schema = ErrorResponse.model_json_schema(ref_template="#/components/schemas/{model}")
        schemas.update(error_schema.pop("$defs", {}))
        schemas["ErrorResponse"] = error_schema
        components.setdefault("securitySchemes", {})["BrowserSession"] = {
            "type": "apiKey",
            "in": "cookie",
            "name": settings.session_cookie,
            "description": "Browser-managed HttpOnly session cookie issued by login. "
            "Swagger cannot set this cookie using Authorize; log in through the same origin.",
        }
        for (method, path), (description, request_example, response_example) in _OPERATIONS.items():
            operation = document["paths"]["/api/v1" + path][method]
            operation["description"] = description
            authenticated = not path.startswith("/auth/") or path in {"/auth/me", "/auth/password"}
            operation["security"] = [{"BrowserSession": []}] if authenticated else []
            for parameter in operation.get("parameters", []):
                if parameter["in"] == "path":
                    parameter["schema"]["format"] = "uuid"
                    parameter["description"] = "Canonical lowercase UUID from a live response."
                elif parameter["name"] == "X-CSRF-Token":
                    parameter["description"] = (
                        "Copy the current csrf_token from GET /api/v1/auth/csrf."
                    )
            if request_example is not None:
                request_media = operation["requestBody"]["content"]["application/json"]
                request_media["example"] = deepcopy(request_example)
            success = (
                "204"
                if method == "delete"
                else (
                    "201"
                    if method == "post"
                    and path in {"/games", "/games/{definition_id}/versions", "/sessions"}
                    else "200"
                )
            )
            responses = operation["responses"]
            responses.pop("422", None)
            if response_example is not None:
                media = responses[success]["content"]["application/json"]
                media["example"] = deepcopy(response_example)
                if path.startswith("/auth/"):
                    properties = {key: {"type": "string"} for key in response_example}
                    if "user_id" in properties:
                        properties["user_id"]["format"] = "uuid"
                    media["schema"] = {
                        "type": "object",
                        "additionalProperties": False,
                        "required": list(properties),
                        "properties": properties,
                    }
            responses.update(_error_responses(_codes(method, path)))
        cached = document
        return document

    app.openapi = documented_openapi  # type: ignore[method-assign]
