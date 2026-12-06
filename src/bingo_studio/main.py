"""Application factory and authentication composition root."""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response

from bingo_studio.application.login_contracts import LoginService
from bingo_studio.infrastructure.auth.login import AuthenticationService
from bingo_studio.infrastructure.db.connection import (
    create_database_engine,
    create_session_factory,
    database_url,
)
from bingo_studio.web.auth_routes import AUTH_PREFIX, auth_router
from bingo_studio.web.auth_security import AttemptLimiter, AuthHttpSettings


def create_app(
    *, settings: AuthHttpSettings | None = None, login_service: LoginService | None = None
) -> FastAPI:
    """Construct an independent application; no automatic database migrations."""
    config = settings if settings is not None else AuthHttpSettings.from_environment()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if login_service is not None:
            app.state.login_service = login_service
            yield
            return
        engine = create_database_engine(database_url())
        try:
            app.state.login_service = AuthenticationService(create_session_factory(engine))
            yield
        finally:
            engine.dispose()

    application = FastAPI(title="Bingo Studio", lifespan=lifespan)
    application.include_router(auth_router(config, AttemptLimiter()))

    @application.middleware("http")
    async def security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        if request.url.path.startswith(AUTH_PREFIX + "/"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @application.get("/health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return application
