"""Minimal application entry point for the foundation milestone."""

from fastapi import FastAPI


def create_app() -> FastAPI:
    """Construct an independent application instance."""
    application = FastAPI(title="Bingo Studio")

    @application.get("/health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return application
