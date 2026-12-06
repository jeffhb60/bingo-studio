"""Cookie-based authentication HTTP boundary; never serialize secret grants."""

import hashlib
import json
import secrets
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from bingo_studio.application.auth_contracts import AuthenticatedIdentity
from bingo_studio.application.login_contracts import LoginService
from bingo_studio.domain.accounts import normalize_username
from bingo_studio.domain.password_policy import encode_candidate, validate_new_password
from bingo_studio.infrastructure.auth.login import SESSION_LIFETIME_US
from bingo_studio.web.auth_security import (
    AttemptLimiter,
    AuthHttpSettings,
    CsrfProtection,
    valid_nonce,
)

MAX_BODY_BYTES = 4096
AUTH_PREFIX = "/api/v1/auth"


def _denied() -> HTTPException:
    return HTTPException(401, "Invalid credentials or session.")


def _invalid() -> HTTPException:
    return HTTPException(400, "Invalid request.")


def _limited(seconds: int = 60) -> HTTPException:
    return HTTPException(
        429, "Too many attempts. Try again later.", headers={"Retry-After": str(seconds)}
    )


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key.")
        result[key] = value
    return result


async def _body(request: Request, names: tuple[str, ...]) -> dict[str, str]:
    media = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if (
        media != "application/json"
        or request.headers.get("content-encoding", "identity") != "identity"
    ):
        raise HTTPException(415, "Use uncompressed application/json.")
    size = request.headers.get("content-length")
    if size is not None:
        if not size.isascii() or not size.isdecimal() or len(size) > 10:
            raise _invalid()
        if int(size) > MAX_BODY_BYTES:
            raise HTTPException(413, "Request too large.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BODY_BYTES:
            raise HTTPException(413, "Request too large.")
        body.extend(chunk)
    try:
        data = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_object)
    except (ValueError, RecursionError):
        raise _invalid() from None
    if not isinstance(data, dict) or set(data) != set(names):
        raise _invalid()
    if any(not isinstance(value, str) for value in data.values()):
        raise _invalid()
    return {name: data[name] for name in names}


def _public(identity: AuthenticatedIdentity) -> dict[str, str]:
    return {"user_id": str(identity.user_id), "username": identity.username}


def _safe_call[T](operation: Callable[[], T]) -> T:
    # Never send or log raw database/crypto errors, which may contain secrets.
    try:
        return operation()
    except Exception:
        raise HTTPException(503, "Authentication service unavailable.") from None


def _docs(*fields: str) -> dict[str, Any]:
    return {
        "parameters": [
            {"name": "X-CSRF-Token", "in": "header", "required": True, "schema": {"type": "string"}}
        ],
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {
                    "schema": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": list(fields),
                        "properties": {
                            name: {
                                "type": "string",
                                **({"format": "password"} if name != "username" else {}),
                            }
                            for name in fields
                        },
                    }
                }
            },
        },
    }


def auth_router(settings: AuthHttpSettings, limiter: AttemptLimiter) -> APIRouter:
    router = APIRouter(prefix=AUTH_PREFIX, tags=["authentication"])
    csrf = CsrfProtection()

    def service(request: Request) -> LoginService:
        # App lifespan wires the trusted service, not client data.
        login: LoginService = request.app.state.login_service
        return login

    def token(request: Request) -> str | None:
        return request.cookies.get(settings.session_cookie)

    def check_target(request: Request) -> None:
        # Do not derive trust from Host or forwarded headers. Proxy topology is deferred.
        hosts = request.headers.getlist("host")
        if len(hosts) != 1 or f"{request.url.scheme}://{hosts[0]}" != settings.origin:
            raise HTTPException(403, "Request origin denied.")

    def guard(request: Request) -> None:
        check_target(request)
        proofs = request.headers.getlist("x-csrf-token")
        if (
            request.headers.getlist("origin") != [settings.origin]
            or len(proofs) != 1
            or not csrf.verify(request.cookies.get(settings.csrf_cookie), token(request), proofs[0])
        ):
            raise HTTPException(403, "CSRF validation failed.")

    def cookie(response: Response, name: str, value: str) -> None:
        response.set_cookie(
            name,
            value,
            max_age=SESSION_LIFETIME_US // 1_000_000,
            path="/",
            secure=settings.secure,
            httponly=True,
            samesite="strict",
        )

    def clear(response: Response) -> None:
        for name in (settings.session_cookie, settings.csrf_cookie):
            response.delete_cookie(
                name, path="/", secure=settings.secure, httponly=True, samesite="strict"
            )

    async def attempt[T](request: Request, subject: str, operation: Callable[[], T]) -> T:
        ip = request.client.host if request.client is not None else "unknown"
        if not limiter.admit(ip, subject):
            raise _limited()
        # Acquire on the event loop before submitting password work; no blocking wait.
        if not limiter.crypto_slots.acquire(blocking=False):
            raise _limited(1)
        try:
            return await run_in_threadpool(_safe_call, operation)
        finally:
            limiter.crypto_slots.release()

    @router.get("/csrf")
    def csrf_token(request: Request, response: Response) -> dict[str, str]:
        check_target(request)
        nonce = request.cookies.get(settings.csrf_cookie)
        if nonce is None or not valid_nonce(nonce):
            nonce = secrets.token_urlsafe(32)
            cookie(response, settings.csrf_cookie, nonce)
        return {"csrf_token": csrf.issue(nonce, token(request))}

    @router.post("/login", openapi_extra=_docs("username", "password"))
    async def login(request: Request, response: Response) -> dict[str, str]:
        guard(request)
        data = await _body(request, ("username", "password"))
        username, password = data["username"], data["password"]
        if len(username) > 256:
            raise _invalid()
        try:
            subject = normalize_username(username)
        except ValueError:
            subject = "invalid"
        try:
            encode_candidate(password)
        except ValueError:
            raise _invalid() from None
        auth = service(request)
        grant = await attempt(request, f"login:{subject}", lambda: auth.login(username, password))
        if grant is None:
            raise _denied()
        cookie(response, settings.session_cookie, grant.token)
        response.delete_cookie(
            settings.csrf_cookie, path="/", secure=settings.secure, httponly=True, samesite="strict"
        )
        return _public(grant.identity)

    @router.get("/me")
    def me(request: Request) -> dict[str, str]:
        check_target(request)
        identity = _safe_call(lambda: service(request).resolve(token(request)))
        if identity is None:
            raise _denied()
        return _public(identity)

    @router.post("/logout", openapi_extra=_docs())
    async def logout(request: Request, response: Response) -> dict[str, str]:
        guard(request)
        await _body(request, ())
        await run_in_threadpool(_safe_call, lambda: service(request).logout(token(request)))
        clear(response)
        return {"status": "ok"}

    @router.post("/password", openapi_extra=_docs("current_password", "new_password"))
    async def password_change(request: Request, response: Response) -> dict[str, str]:
        guard(request)
        data = await _body(request, ("current_password", "new_password"))
        try:
            encode_candidate(data["current_password"])
            validate_new_password(data["new_password"])
        except ValueError:
            raise _invalid() from None
        session = token(request)
        if session is None or not valid_nonce(session):
            raise _denied()
        subject = hashlib.sha256(session.encode("ascii")).hexdigest()
        auth = service(request)
        changed = await attempt(
            request,
            f"change:{subject}",
            lambda: auth.change_password(session, data["current_password"], data["new_password"]),
        )
        if not changed:
            raise _denied()
        clear(response)
        return {"status": "ok"}

    return router
