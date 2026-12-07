"""Application factory and authentication composition root."""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response

from bingo_studio.application.game_ports import AuthenticatedGamePort
from bingo_studio.application.login_contracts import LoginService
from bingo_studio.infrastructure.auth.login import AuthenticationService
from bingo_studio.infrastructure.auth.ownership import AuthenticatedGames
from bingo_studio.infrastructure.db.connection import (
    create_database_engine,
    create_session_factory,
    database_url,
)
from bingo_studio.web.api_documentation import install_api_documentation
from bingo_studio.web.api_errors import (
    ErrorCode,
    error_response,
    is_api_request,
    register_api_errors,
)
from bingo_studio.web.auth_routes import auth_router
from bingo_studio.web.auth_security import AttemptLimiter, AuthHttpSettings
from bingo_studio.web.browser_security import BrowserSecurity
from bingo_studio.web.game_routes import game_router
from bingo_studio.web.ui_routes import install_ui


def create_app(
    *,
    settings: AuthHttpSettings | None = None,
    login_service: LoginService | None = None,
    game_port: AuthenticatedGamePort | None = None,
) -> FastAPI:
    """Construct an independent application; no automatic database migrations."""
    config = settings if settings is not None else AuthHttpSettings.from_environment()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if login_service is not None and game_port is not None:
            app.state.login_service = login_service
            app.state.game_port = game_port
            yield
            return
        engine = create_database_engine(database_url())
        try:
            factory = create_session_factory(engine)
            app.state.login_service = (
                login_service if login_service is not None else AuthenticationService(factory)
            )
            app.state.game_port = (
                game_port if game_port is not None else AuthenticatedGames(factory)
            )
            yield
        finally:
            engine.dispose()

    application = FastAPI(title="Bingo Studio", version="0.5.0", lifespan=lifespan)
    register_api_errors(application)
    security = BrowserSecurity(config)
    application.include_router(auth_router(config, AttemptLimiter(), security))
    application.include_router(game_router(security))

    @application.middleware("http")
    async def security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        try:
            response = await call_next(request)
        except Exception:
            if not is_api_request(request):
                raise
            # Final API boundary: do not expose/log arbitrary exception text.
            # Operational sanitized logging and audit policy are Phase 7 work.
            response = error_response(ErrorCode.INTERNAL_ERROR)
        if is_api_request(request):
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @application.get("/health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    install_ui(application)
    install_api_documentation(application, config)
    return application
