"""Public HTML shell and local assets; private operations stay in the existing API."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from jinja2 import Environment, PackageLoader, StrictUndefined, select_autoescape
from starlette.staticfiles import StaticFiles

_PAGE_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'self'; script-src 'self'; "
        "img-src 'self'; connect-src 'self'; form-action 'self'; "
        "base-uri 'none'; frame-ancestors 'none'"
    ),
}


def template_environment() -> Environment:
    """All HTML templates escape interpolated text by default."""
    return Environment(
        loader=PackageLoader("bingo_studio.web", "templates"),
        autoescape=select_autoescape(default=True, default_for_string=True),
        undefined=StrictUndefined,
    )


def install_ui(app: FastAPI) -> None:
    """Mount package-local assets and a read-only public entry page."""
    templates = template_environment()
    app.mount(
        "/assets",
        StaticFiles(directory=Path(__file__).with_name("static"), follow_symlink=False),
        name="assets",
    )

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def home() -> HTMLResponse:
        # No identity, cookies, storage access or private state in the public shell.
        html = templates.get_template("shell.html").render(
            page_title="Welcome", site_title="Bingo Studio", accent="lime"
        )
        return HTMLResponse(html, headers=_PAGE_HEADERS)
