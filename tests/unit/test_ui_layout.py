"""Public layout contract, static assets and template escaping."""

import pytest
from fastapi.testclient import TestClient

from bingo_studio.main import create_app
from bingo_studio.web.ui_routes import template_environment


@pytest.fixture
def client():
    # The shell needs no startup database or authentication operation.
    return TestClient(create_app())


def test_public_shell_has_landmarks_and_no_private_content(client):
    response = client.get("/?username=private-input&accent=rose")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert '<html lang="en" data-accent="lime">' in response.text
    assert '<nav class="bs-nav" aria-label="Main navigation">' in response.text
    assert 'id="main-content" tabindex="-1"' in response.text
    assert 'href="#main-content"' in response.text
    assert 'aria-current="page"' in response.text
    assert "Coming soon" in response.text
    assert "private-input" not in response.text
    assert "set-cookie" not in response.headers
    assert "<script" not in response.text


def test_page_security_headers(client):
    response = client.get("/")
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"
    policy = response.headers["content-security-policy"]
    assert "default-src 'none'" in policy
    assert "frame-ancestors 'none'" in policy
    assert "'unsafe-inline'" not in policy
    assert "'unsafe-eval'" not in policy


@pytest.mark.parametrize("filename", ["design.css", "layout.css"])
def test_local_stylesheets(client, filename):
    page = client.get("/").text
    assert f'href="/assets/{filename}"' in page
    response = client.get(f"/assets/{filename}")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/css")
    assert "bs-" in response.text


@pytest.mark.parametrize("path", ["/assets/missing.css", "/assets/../templates/base.html"])
def test_nonpublic_asset_is_not_served(client, path):
    assert client.get(path).status_code == 404


def test_layout_is_not_an_api_operation(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert "/" not in paths
    assert len([path for path in paths if path.startswith("/api/v1/")]) == 14
    assert sum(len(methods) for path, methods in paths.items() if path.startswith("/api/v1/")) == 18
    assert client.get("/health").json() == {"status": "ok"}
    assert client.post("/").status_code == 405


def test_template_text_is_escaped():
    html = (
        template_environment()
        .get_template("shell.html")
        .render(
            page_title="<script>alert(1)</script>",
            site_title='"<img src=x onerror=alert(1)>',
            accent="lime",
        )
    )
    assert "<script>" not in html and "<img" not in html
    assert "&lt;script&gt;" in html and "&lt;img" in html
