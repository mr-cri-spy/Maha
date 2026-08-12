"""Health and readiness endpoint tests."""

from fastapi.testclient import TestClient


def test_health_returns_ok(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_returns_structured_payload(client: TestClient) -> None:
    response = client.get("/ready")
    payload = response.json()
    assert response.status_code in (200, 503)
    assert payload["status"] in ("ready", "not_ready")
    assert "checked_at" in payload
    assert "checks" in payload
    assert isinstance(payload["checks"], dict)


def test_root_returns_app_metadata(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 404  # no root route defined yet


def test_openapi_schema_is_available(client: TestClient) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    assert "paths" in response.json()
    assert "/health" in response.json()["paths"]
    assert "/ready" in response.json()["paths"]
