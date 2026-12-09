"""Phase 13 security hardening, login rate limit, production CORS, and SQLi regression tests."""

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security_middleware import login_rate_limiter
from app.db.seed import seed_hospitals
from app.db.session import dispose_engine, init_engine
from app.main import app
from app.services.user_service import create_initial_super_admin

TEST_JWT_SECRET = "test-only-referrix-security-phase13-secret-key-32"


def test_security_headers_rate_limiting_production_cors_and_sqli_guards(
    test_database_url: str,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify HTTP security headers, login brute-force 429 limit, CORS check, and parameterized queries."""
    dispose_engine()
    login_rate_limiter.reset()
    settings = Settings(
        _env_file=None,
        DATABASE_URL=test_database_url,
        TEST_DATABASE_URL=test_database_url,
        JWT_SECRET_KEY=TEST_JWT_SECRET,
        JWT_ALGORITHM="HS256",
        AUTH_RATE_LIMIT_MAX_ATTEMPTS=4,
        AUTH_RATE_LIMIT_WINDOW_SECONDS=60,
    )
    get_settings.cache_clear()
    for target in (
        "app.core.config.get_settings",
        "app.core.security.get_settings",
        "app.services.auth_service.get_settings",
        "app.db.session.get_settings",
        "app.api.v1.endpoints.auth.get_settings",
        "app.api.v1.endpoints.health.get_settings",
    ):
        monkeypatch.setattr(target, lambda: settings)

    init_engine(settings)
    seed_hospitals(db_session)
    create_initial_super_admin(
        db_session,
        email="sec.admin@referrix-health.org",
        full_name="Security Admin",
        password="SecurityAdmin!2026",
    )
    db_session.commit()

    client = TestClient(app)

    # 1. Security headers present on every HTTP response
    root_res = client.get("/")
    assert root_res.status_code == 200
    assert root_res.headers.get("x-content-type-options") == "nosniff"
    assert root_res.headers.get("x-frame-options") == "DENY"
    assert root_res.headers.get("referrer-policy") == "no-referrer"

    # 2. Brute-force login protection enforces 429 + Retry-After after 4 failures
    for _ in range(4):
        fail_res = client.post(
            "/api/v1/auth/login",
            json={"email": "sec.admin@referrix-health.org", "password": "WrongPassword!1"},
        )
        assert fail_res.status_code == 401

    throttled_res = client.post(
        "/api/v1/auth/login",
        json={"email": "sec.admin@referrix-health.org", "password": "WrongPassword!1"},
    )
    assert throttled_res.status_code == 429
    assert throttled_res.headers.get("retry-after") is not None
    login_rate_limiter.reset()

    # 3. SQL injection string in search query is safely parameterized
    ok_login = client.post(
        "/api/v1/auth/login",
        json={"email": "sec.admin@referrix-health.org", "password": "SecurityAdmin!2026"},
    )
    token = ok_login.json()["access_token"]
    sqli_res = client.get(
        "/api/v1/admin/hospitals?q=' OR '1'='1'; DROP TABLE hospitals;--",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert sqli_res.status_code == 200
    assert sqli_res.json() == []

    # 4. Production CORS guard rejects wildcard and insecure localhost origins
    prod_wildcard = Settings(
        _env_file=None,
        APP_ENV="production",
        JWT_SECRET_KEY="Prod-Strong-Unique-Secret-Key-At-Least-48-Characters-XYZ987",
        CORS_ORIGINS="*",
    )
    assert prod_wildcard.has_secure_cors_for_production is False

    prod_localhost = Settings(
        _env_file=None,
        APP_ENV="production",
        JWT_SECRET_KEY="Prod-Strong-Unique-Secret-Key-At-Least-48-Characters-XYZ987",
        CORS_ORIGINS="http://localhost:5173",
    )
    assert prod_localhost.has_secure_cors_for_production is False

    prod_valid = Settings(
        _env_file=None,
        APP_ENV="production",
        JWT_SECRET_KEY="Prod-Strong-Unique-Secret-Key-At-Least-48-Characters-XYZ987",
        CORS_ORIGINS="https://app.referrix.org",
    )
    assert prod_valid.has_secure_cors_for_production is True
