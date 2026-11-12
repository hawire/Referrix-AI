"""Tests for the Phase 1 health-check and root endpoints."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_root_endpoint_returns_service_metadata() -> None:
    """Verify the root endpoint returns service name, version, and health path."""
    response = client.get("/")
    assert response.status_code == 200
    payload = response.json()
    assert payload["service"] == "Referrix AI"
    assert payload["version"] == "0.1.0"
    assert payload["health"] == "/api/v1/health"


def test_health_endpoint_returns_ok_status() -> None:
    """Verify GET /api/v1/health returns a valid Phase 1 health response."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "Referrix AI"
    assert payload["version"] == "0.1.0"
    assert payload["environment"] == "development"
    assert payload["database"] == "pending_phase_2"
    assert "timestamp" in payload
