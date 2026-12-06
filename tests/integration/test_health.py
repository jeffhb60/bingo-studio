from fastapi.testclient import TestClient

from bingo_studio.main import create_app


def test_health_returns_ok() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_is_read_only() -> None:
    with TestClient(create_app()) as client:
        response = client.post("/health")
    assert response.status_code == 405


def test_openapi_contains_health_route() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/openapi.json")
    assert response.status_code == 200
    assert "/health" in response.json()["paths"]
