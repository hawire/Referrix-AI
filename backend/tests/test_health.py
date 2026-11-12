"""Tests for root endpoint and database-aware health-check behavior."""

from fastapi.testclient import TestClient
import pytest

from app.core.config import Settings
from app.db.session import dispose_engine
from app.main import app

client = TestClient(app)


def test_root_endpoint_returns_service_metadata() -> None:
    """Verify the root endpoint preserves Phase 1 metadata and health link."""
    response = client.get("/")
    assert response.status_code == 200
    payload = response.json()
    assert payload["service"] == "Referrix AI"
    assert payload["version"] == "0.1.0"
    assert payload["health"] == "/api/v1/health"


def test_health_endpoint_reports_connected_database(
    monkeypatch: pytest.MonkeyPatch,
    test_database_url: str,
) -> None:
    """Verify GET /api/v1/health reports connected when PostgreSQL is reachable."""
    dispose_engine()
    monkeypatch.setattr(
        "app.api.v1.endpoints.health.get_settings",
        lambda: Settings(_env_file=None, DATABASE_URL=test_database_url),
    )

    response = client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "Referrix AI"
    assert payload["version"] == "0.1.0"
    assert payload["environment"] == "development"
    assert payload["database"] == "connected"
    assert payload["database_detail"] is None
    assert "timestamp" in payload


def test_health_endpoint_reports_not_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify GET /api/v1/health distinguishes missing DATABASE_URL configuration."""
    dispose_engine()
    monkeypatch.setattr(
        "app.api.v1.endpoints.health.get_settings",
        lambda: Settings(_env_file=None, DATABASE_URL=None),
    )

    response = client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["database"] == "not_configured"
    assert payload["database_detail"] == "DATABASE_URL is not set."


def test_health_endpoint_reports_unavailable_without_leaking_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify failed DB connection reports unavailable and never exposes secrets."""
    dispose_engine()
    secret_pw = "super-secret-db-password"
    unreachable_url = f"postgresql+psycopg://baduser:{secret_pw}@127.0.0.1:59999/nonexistent"
    monkeypatch.setattr(
        "app.api.v1.endpoints.health.get_settings",
        lambda: Settings(_env_file=None, DATABASE_URL=unreachable_url),
    )

    response = client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["database"] == "unavailable"
    assert payload["database_detail"] is not None
    assert secret_pw not in payload["database_detail"]
