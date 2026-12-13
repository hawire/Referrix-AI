"""Comprehensive Phase 3 authentication, RBAC, hospital-scope, and Super Admin security tests."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json
import logging
import os
import threading
import uuid

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.init_super_admin import run_cli
from app.core.security_middleware import bootstrap_rate_limiter
from app.core.security import (
    InvalidTokenError,
    JwtNotConfiguredError,
    TokenExpiredError,
    create_access_token,
    decode_access_token,
    hash_password,
    validate_jwt_configuration,
    verify_password,
)
from app.db.seed import seed_hospitals
from app.db.session import dispose_engine, init_engine
from app.main import app
from app.models import AuditLog, Hospital, HospitalLiaisonAssignment, LiaisonRole, User, UserRole
from app.services.user_service import DuplicateSuperAdminError, create_initial_super_admin

TEST_JWT_SECRET = "test-only-referrix-jwt-secret-key-minimum-32-chars"


@pytest.fixture()
def api_client(
    test_database_url: str,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> TestClient:
    """Provide a FastAPI TestClient wired to the isolated PostgreSQL test database."""
    dispose_engine()
    test_settings = Settings(
        _env_file=None,
        DATABASE_URL=test_database_url,
        TEST_DATABASE_URL=test_database_url,
        JWT_SECRET_KEY=TEST_JWT_SECRET,
        JWT_ALGORITHM="HS256",
        ACCESS_TOKEN_EXPIRE_MINUTES=30,
    )
    get_settings.cache_clear()
    monkeypatch.setattr("app.core.config.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.core.security.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.services.auth_service.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.db.session.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.api.v1.endpoints.health.get_settings", lambda: test_settings)
    init_engine(test_settings)
    return TestClient(app)


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_password_hashing_uses_argon2_salting_and_never_stores_plaintext() -> None:
    """Verify Argon2id hashing produces distinct salted hashes and rejects bad inputs."""
    secret = "ClinicalPass!2026#"
    h1 = hash_password(secret)
    h2 = hash_password(secret)

    assert h1 != secret
    assert h1.startswith("$argon2")
    assert h1 != h2
    assert verify_password(secret, h1) is True
    assert verify_password(secret, h2) is True
    assert verify_password("WrongPassword", h1) is False
    assert verify_password("", h1) is False
    assert verify_password(secret, "not-a-valid-hash") is False


def test_jwt_creation_validation_and_expiration() -> None:
    """Verify signed JWT validation rejects expired and tampered tokens."""
    cfg = Settings(
        _env_file=None,
        JWT_SECRET_KEY=TEST_JWT_SECRET,
        JWT_ALGORITHM="HS256",
        ACCESS_TOKEN_EXPIRE_MINUTES=30,
    )
    token, _ = create_access_token(
        subject=str(uuid.uuid4()),
        role=UserRole.SUPER_ADMIN.value,
        email="admin@referrix-health.org",
        settings=cfg,
    )
    decoded = decode_access_token(token, settings=cfg)
    assert decoded["role"] == "SUPER_ADMIN"
    assert decoded["type"] == "access"

    # Tampered token rejected
    parts = token.split(".")
    tampered = f"{parts[0]}.{parts[1]}.tampered_sig"
    with pytest.raises(InvalidTokenError):
        decode_access_token(tampered, settings=cfg)

    # Expired token rejected
    expired_token, _ = create_access_token(
        subject=str(uuid.uuid4()),
        role=UserRole.SUPER_ADMIN.value,
        email="admin@referrix-health.org",
        expires_delta=timedelta(seconds=-5),
        settings=cfg,
    )
    with pytest.raises(TokenExpiredError):
        decode_access_token(expired_token, settings=cfg)


def test_super_admin_initialization_and_duplicate_prevention(
    db_session: Session,
    test_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify Super Admin CLI & service initialize once, block duplicates, and hide secrets."""
    dispose_engine()
    cli_settings = Settings(
        _env_file=None,
        DATABASE_URL=test_database_url,
        TEST_DATABASE_URL=test_database_url,
        JWT_SECRET_KEY=TEST_JWT_SECRET,
    )
    monkeypatch.setattr("app.db.session.get_settings", lambda: cli_settings)

    secret_pw = "UltraSecretAdmin#2026"
    monkeypatch.setenv("SUPER_ADMIN_EMAIL", "superadmin@referrix-health.org")
    monkeypatch.setenv("SUPER_ADMIN_FULL_NAME", "Primary Super Admin")
    monkeypatch.setenv("SUPER_ADMIN_PASSWORD", secret_pw)

    exit_code_first = run_cli()
    out_first = capsys.readouterr()
    assert exit_code_first == 0
    assert "superadmin@referrix-health.org" in out_first.out
    assert secret_pw not in out_first.out
    assert secret_pw not in out_first.err

    # Stored password must be hashed, never plaintext
    admin = db_session.scalar(select(User).where(User.email == "superadmin@referrix-health.org"))
    assert admin is not None
    assert admin.role == UserRole.SUPER_ADMIN
    assert admin.hashed_password != secret_pw
    assert verify_password(secret_pw, admin.hashed_password) is True

    # Second CLI invocation must be blocked
    exit_code_second = run_cli()
    out_second = capsys.readouterr()
    assert exit_code_second == 1
    assert "Duplicate initialization aborted" in out_second.out
    assert secret_pw not in out_second.out

    # Service-level duplicate check must also raise
    with pytest.raises(DuplicateSuperAdminError):
        create_initial_super_admin(
            db_session,
            email="second.admin@referrix-health.org",
            full_name="Second Admin",
            password="AnotherStrongPassword123",
        )

    super_admin_count = db_session.scalar(
        select(func.count(User.id)).where(User.role == UserRole.SUPER_ADMIN)
    )
    assert super_admin_count == 1
    assert os.environ.get("SUPER_ADMIN_PASSWORD") == secret_pw


def test_login_failures_and_unauthenticated_requests(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Verify unknown email, wrong password, disabled login, and unauthenticated endpoints."""
    admin = create_initial_super_admin(
        db_session,
        email="auth.admin@referrix-health.org",
        full_name="Auth Test Admin",
        password="StrongAdminPassword!1",
    )
    db_session.commit()

    # Unknown email -> 401
    resp_unknown = api_client.post(
        "/api/v1/auth/login",
        json={"email": "missing@referrix-health.org", "password": "SomePassword!123"},
    )
    assert resp_unknown.status_code == 401

    # Invalid password -> 401
    resp_bad_pw = api_client.post(
        "/api/v1/auth/login",
        json={"email": "auth.admin@referrix-health.org", "password": "WrongPassword!123"},
    )
    assert resp_bad_pw.status_code == 401
    assert resp_unknown.json()["detail"] == resp_bad_pw.json()["detail"]

    # Unauthenticated requests -> 401
    for path in (
        "/api/v1/auth/me",
        "/api/v1/users/me",
        "/api/v1/hospitals",
        "/api/v1/admin/overview",
        "/api/v1/admin/users",
    ):
        assert api_client.get(path).status_code == 401
    assert api_client.post("/api/v1/auth/logout").status_code == 401

    # Invalid / expired Bearer token -> 401
    assert (
        api_client.get("/api/v1/auth/me", headers=_auth_header("invalid.jwt.token")).status_code
        == 401
    )
    expired_token, _ = create_access_token(
        subject=str(admin.id),
        role=admin.role.value,
        email=admin.email,
        expires_delta=timedelta(seconds=-10),
        settings=Settings(_env_file=None, JWT_SECRET_KEY=TEST_JWT_SECRET),
    )
    assert api_client.get("/api/v1/auth/me", headers=_auth_header(expired_token)).status_code == 401


def test_rbac_user_management_disabled_account_and_hospital_isolation(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Verify full Super Admin user lifecycle, RBAC 403s, disabled rejection, and hospital scope."""
    seed_hospitals(db_session)
    create_initial_super_admin(
        db_session,
        email="root.admin@referrix-health.org",
        full_name="Root Super Admin",
        password="SuperAdminPass!2026",
    )
    db_session.commit()

    hospitals = db_session.scalars(select(Hospital).order_by(Hospital.code.asc())).all()
    assert len(hospitals) == 5
    hosp_a, hosp_b = hospitals[0], hospitals[1]

    # 1. Valid Super Admin login
    login_admin = api_client.post(
        "/api/v1/auth/login",
        json={"email": "root.admin@referrix-health.org", "password": "SuperAdminPass!2026"},
    )
    assert login_admin.status_code == 200
    admin_payload = login_admin.json()
    admin_token = admin_payload["access_token"]
    assert admin_payload["user"]["role"] == "SUPER_ADMIN"
    assert "hashed_password" not in json.dumps(admin_payload)

    # 2. Super Admin fetches real network overview (5 seeded hospitals)
    overview_resp = api_client.get("/api/v1/admin/overview", headers=_auth_header(admin_token))
    assert overview_resp.status_code == 200
    overview = overview_resp.json()
    assert overview["stats"]["total_hospitals"] == 5
    assert overview["stats"]["demo_seed_hospitals"] == 5

    # 3. Super Admin creates Referring Liaison (Hospital A) and Receiving Liaison (Hospital B)
    create_ref = api_client.post(
        "/api/v1/admin/users",
        headers=_auth_header(admin_token),
        json={
            "email": "ref.liaison@gondar-hospital.org",
            "full_name": "Gondar Referring Liaison",
            "password": "LiaisonPass!2026",
            "role": "REFERRING_LIAISON",
            "primary_hospital_id": str(hosp_a.id),
            "create_primary_assignment": True,
        },
    )
    assert create_ref.status_code == 201
    ref_user = create_ref.json()
    assert ref_user["primary_hospital_id"] == str(hosp_a.id)
    assert len(ref_user["liaison_assignments"]) == 1

    create_rec = api_client.post(
        "/api/v1/admin/users",
        headers=_auth_header(admin_token),
        json={
            "email": "rec.liaison@bahirdar-hospital.org",
            "full_name": "Bahir Dar Receiving Liaison",
            "password": "LiaisonPass!2026",
            "role": "RECEIVING_LIAISON",
            "primary_hospital_id": str(hosp_b.id),
            "create_primary_assignment": True,
        },
    )
    assert create_rec.status_code == 201
    rec_user = create_rec.json()

    # 4. Referring Liaison login and RBAC restrictions
    ref_login = api_client.post(
        "/api/v1/auth/login",
        json={"email": "ref.liaison@gondar-hospital.org", "password": "LiaisonPass!2026"},
    )
    assert ref_login.status_code == 200
    ref_token = ref_login.json()["access_token"]

    # Liaison profile endpoint works
    me_resp = api_client.get("/api/v1/users/me", headers=_auth_header(ref_token))
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "ref.liaison@gondar-hospital.org"

    # Liaison CANNOT access Super Admin endpoints -> 403
    assert (
        api_client.get("/api/v1/admin/overview", headers=_auth_header(ref_token)).status_code == 403
    )
    assert api_client.get("/api/v1/admin/users", headers=_auth_header(ref_token)).status_code == 403
    assert (
        api_client.post(
            "/api/v1/admin/users",
            headers=_auth_header(ref_token),
            json={
                "email": "unauth@referrix-health.org",
                "full_name": "Unauthorized",
                "password": "Password1234!",
                "role": "REFERRING_LIAISON",
            },
        ).status_code
        == 403
    )

    # 5. Hospital-specific isolation: Liaison A sees ONLY Hospital A
    scoped_list = api_client.get("/api/v1/hospitals", headers=_auth_header(ref_token))
    assert scoped_list.status_code == 200
    scoped_ids = [item["id"] for item in scoped_list.json()]
    assert scoped_ids == [str(hosp_a.id)]

    assert (
        api_client.get(f"/api/v1/hospitals/{hosp_a.id}", headers=_auth_header(ref_token)).status_code
        == 200
    )
    assert (
        api_client.get(f"/api/v1/hospitals/{hosp_b.id}", headers=_auth_header(ref_token)).status_code
        == 403
    )
    assert (
        api_client.get(
            f"/api/v1/hospitals/{uuid.uuid4()}", headers=_auth_header(ref_token)
        ).status_code
        == 403
    )

    # 6. Super Admin assigns Receiving Liaison to Hospital A as well and verifies expanded scope
    add_assign = api_client.post(
        f"/api/v1/admin/users/{rec_user['id']}/assignments",
        headers=_auth_header(admin_token),
        json={
            "hospital_id": str(hosp_a.id),
            "liaison_role": LiaisonRole.RECEIVING.value,
            "is_primary": False,
        },
    )
    assert add_assign.status_code == 201

    rec_login = api_client.post(
        "/api/v1/auth/login",
        json={"email": "rec.liaison@bahirdar-hospital.org", "password": "LiaisonPass!2026"},
    )
    assert rec_login.status_code == 200
    rec_token = rec_login.json()["access_token"]
    assert (
        api_client.get(f"/api/v1/hospitals/{hosp_a.id}", headers=_auth_header(rec_token)).status_code
        == 200
    )

    # 7. Super Admin deactivates Referring Liaison -> existing JWT & login immediately blocked (403)
    deactivate_resp = api_client.patch(
        f"/api/v1/admin/users/{ref_user['id']}/status",
        headers=_auth_header(admin_token),
        json={"is_active": False},
    )
    assert deactivate_resp.status_code == 200
    assert deactivate_resp.json()["is_active"] is False

    assert api_client.get("/api/v1/auth/me", headers=_auth_header(ref_token)).status_code == 403
    disabled_login = api_client.post(
        "/api/v1/auth/login",
        json={"email": "ref.liaison@gondar-hospital.org", "password": "LiaisonPass!2026"},
    )
    assert disabled_login.status_code == 403

    # Re-activating restores login
    reactivate_resp = api_client.patch(
        f"/api/v1/admin/users/{ref_user['id']}/status",
        headers=_auth_header(admin_token),
        json={"is_active": True},
    )
    assert reactivate_resp.status_code == 200
    assert reactivate_resp.json()["is_active"] is True

    # 8. Audited logout
    logout_resp = api_client.post("/api/v1/auth/logout", headers=_auth_header(admin_token))
    assert logout_resp.status_code == 200
    audit_actions = set(db_session.scalars(select(AuditLog.action)).all())
    assert "AUTH_LOGIN_SUCCESS" in audit_actions
    assert "AUTH_LOGOUT" in audit_actions
    assert "USER_CREATED" in audit_actions
    assert "USER_DEACTIVATED" in audit_actions
    assert "LIAISON_ASSIGNMENT_CREATED" in audit_actions

    # Confirm assignment rows persisted
    assignment_count = db_session.scalar(select(func.count(HospitalLiaisonAssignment.id)))
    assert assignment_count == 3


def test_production_jwt_configuration_rejects_weak_and_placeholder_secrets() -> None:
    """Verify production JWT validation blocks missing, weak, placeholder, and unsafe algorithms."""
    # Unsupported algorithm rejected at Settings validation
    with pytest.raises(ValidationError):
        Settings(_env_file=None, JWT_ALGORITHM="none", JWT_SECRET_KEY=TEST_JWT_SECRET)

    # Missing or short secret rejected
    with pytest.raises(JwtNotConfiguredError):
        validate_jwt_configuration(Settings(_env_file=None, APP_ENV="production", JWT_SECRET_KEY=None))
    with pytest.raises(JwtNotConfiguredError):
        validate_jwt_configuration(Settings(_env_file=None, APP_ENV="production", JWT_SECRET_KEY="too-short"))

    # Placeholder secret rejected even when >= 32 characters
    with pytest.raises(JwtNotConfiguredError):
        validate_jwt_configuration(
            Settings(
                _env_file=None,
                APP_ENV="production",
                JWT_SECRET_KEY="replace-with-strong-random-secret-at-least-32-chars",
            )
        )

    # Local dev secret and low-entropy secret rejected in production
    with pytest.raises(JwtNotConfiguredError):
        validate_jwt_configuration(
            Settings(
                _env_file=None,
                APP_ENV="production",
                JWT_SECRET_KEY="referrix-local-dev-jwt-secret-key-2026-change-in-production",
            )
        )
    with pytest.raises(JwtNotConfiguredError):
        validate_jwt_configuration(
            Settings(_env_file=None, APP_ENV="production", JWT_SECRET_KEY="a" * 40)
        )

    # Strong high-entropy secret succeeds in production
    strong_secret = "xK9!mP2$vL7@qR4#nT8^wZ5&bC3*yF6%"
    secret, cfg = validate_jwt_configuration(
        Settings(_env_file=None, APP_ENV="production", JWT_SECRET_KEY=strong_secret)
    )
    assert secret == strong_secret
    assert cfg.is_jwt_configured is True


def test_deactivating_liaison_assignment_or_hospital_revokes_hospital_access(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Verify deactivated liaison assignments or inactive hospitals revoke scoped hospital access."""
    seed_hospitals(db_session)
    admin = create_initial_super_admin(
        db_session,
        email="scope.admin@referrix-health.org",
        full_name="Scope Admin",
        password="AdminStrongPass!2026",
    )
    db_session.commit()

    hospitals = db_session.scalars(select(Hospital).order_by(Hospital.code.asc())).all()
    hosp_a, hosp_b = hospitals[0], hospitals[1]

    admin_login = api_client.post(
        "/api/v1/auth/login",
        json={"email": "scope.admin@referrix-health.org", "password": "AdminStrongPass!2026"},
    )
    admin_token = admin_login.json()["access_token"]

    # Create liaison assigned to hosp_a
    create_liaison = api_client.post(
        "/api/v1/admin/users",
        headers=_auth_header(admin_token),
        json={
            "email": "scope.liaison@gondar-hospital.org",
            "full_name": "Scoped Liaison",
            "password": "LiaisonPass!2026",
            "role": "REFERRING_LIAISON",
            "primary_hospital_id": str(hosp_a.id),
            "create_primary_assignment": True,
        },
    )
    assert create_liaison.status_code == 201
    liaison_data = create_liaison.json()
    assignment_id = liaison_data["liaison_assignments"][0]["id"]

    liaison_login = api_client.post(
        "/api/v1/auth/login",
        json={"email": "scope.liaison@gondar-hospital.org", "password": "LiaisonPass!2026"},
    )
    liaison_token = liaison_login.json()["access_token"]
    assert (
        api_client.get(f"/api/v1/hospitals/{hosp_a.id}", headers=_auth_header(liaison_token)).status_code
        == 200
    )

    # Super Admin deactivates the liaison assignment -> primary_hospital_id must NOT leak access
    revoke_resp = api_client.patch(
        f"/api/v1/admin/assignments/{assignment_id}/status",
        headers=_auth_header(admin_token),
        json={"is_active": False},
    )
    assert revoke_resp.status_code == 200
    assert (
        api_client.get(f"/api/v1/hospitals/{hosp_a.id}", headers=_auth_header(liaison_token)).status_code
        == 403
    )
    assert api_client.get("/api/v1/hospitals", headers=_auth_header(liaison_token)).json() == []

    # Query/body manipulation attempts cannot bypass hospital isolation or role checks
    assert (
        api_client.get(
            f"/api/v1/hospitals?hospital_id={hosp_b.id}", headers=_auth_header(liaison_token)
        ).json()
        == []
    )
    assert (
        api_client.patch(
            f"/api/v1/admin/users/{liaison_data['id']}/hospital",
            headers=_auth_header(liaison_token),
            json={"hospital_id": str(hosp_b.id)},
        ).status_code
        == 403
    )

    # Reactivating assignment restores access, while deactivating the Hospital revokes liaison access
    assert (
        api_client.patch(
            f"/api/v1/admin/assignments/{assignment_id}/status",
            headers=_auth_header(admin_token),
            json={"is_active": True},
        ).status_code
        == 200
    )
    assert (
        api_client.get(f"/api/v1/hospitals/{hosp_a.id}", headers=_auth_header(liaison_token)).status_code
        == 200
    )

    hosp_a.is_active = False
    db_session.commit()
    assert (
        api_client.get(f"/api/v1/hospitals/{hosp_a.id}", headers=_auth_header(liaison_token)).status_code
        == 403
    )
    # Super Admin still retains visibility across inactive hospitals
    assert (
        api_client.get(f"/api/v1/hospitals/{hosp_a.id}", headers=_auth_header(admin_token)).status_code
        == 200
    )
    assert admin.id is not None


def test_stateless_logout_audits_but_does_not_revoke_existing_jwt(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Empirically verify stateless Bearer JWT behavior after POST /api/v1/auth/logout."""
    create_initial_super_admin(
        db_session,
        email="logout.audit@referrix-health.org",
        full_name="Logout Audit Admin",
        password="AdminStrongPass!2026",
    )
    db_session.commit()

    login_resp = api_client.post(
        "/api/v1/auth/login",
        json={"email": "logout.audit@referrix-health.org", "password": "AdminStrongPass!2026"},
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]

    logout_resp = api_client.post("/api/v1/auth/logout", headers=_auth_header(token))
    assert logout_resp.status_code == 200

    # Documented limitation: stateless JWT remains accepted by backend until exp
    post_logout_me = api_client.get("/api/v1/auth/me", headers=_auth_header(token))
    assert post_logout_me.status_code == 200


def test_super_admin_bootstrap_security_guards_and_single_creation(
    test_database_url: str,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify bootstrap endpoint fails closed, enforces rate limit/token/SecretStr, and cannot mutate accounts."""
    bootstrap_rate_limiter.reset()
    dispose_engine()

    active_settings = Settings(
        _env_file=None,
        DATABASE_URL=test_database_url,
        TEST_DATABASE_URL=test_database_url,
        JWT_SECRET_KEY=TEST_JWT_SECRET,
        JWT_ALGORITHM="HS256",
        ACCESS_TOKEN_EXPIRE_MINUTES=30,
        SUPER_ADMIN_BOOTSTRAP_TOKEN=None,
        BOOTSTRAP_RATE_LIMIT_MAX_ATTEMPTS=4,
    )
    monkeypatch.setattr("app.core.config.get_settings", lambda: active_settings)
    monkeypatch.setattr("app.core.security.get_settings", lambda: active_settings)
    monkeypatch.setattr("app.services.auth_service.get_settings", lambda: active_settings)
    monkeypatch.setattr("app.db.session.get_settings", lambda: active_settings)
    monkeypatch.setattr("app.api.v1.endpoints.auth.get_settings", lambda: active_settings)
    init_engine(active_settings)

    client = TestClient(app)
    secret_password = "BootstrapSuperSecret!2026"
    payload = {
        "email": "first.superadmin@referrix-health.org",
        "full_name": "Initial Super Admin",
        "password": secret_password,
    }

    try:
        # 1. Disabled by default when SUPER_ADMIN_BOOTSTRAP_TOKEN is unset -> 404
        assert client.post("/api/v1/auth/bootstrap-super-admin", json=payload).status_code == 404

        # 2. Weak or placeholder bootstrap token also fails closed -> 404
        for bad_cfg_token in (
            "too-short-token",
            "replace-with-a-random-minimum-32-character-token",
            "referrix-local-dev-bootstrap-token-32chars",
            "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        ):
            active_settings = active_settings.model_copy(
                update={"SUPER_ADMIN_BOOTSTRAP_TOKEN": bad_cfg_token}
            )
            assert (
                client.post(
                    "/api/v1/auth/bootstrap-super-admin",
                    headers={"X-Bootstrap-Token": bad_cfg_token},
                    json=payload,
                ).status_code
                == 404
            )

        # 3. Enable strong high-entropy bootstrap token
        strong_token = "Boot9#Lm2Pq7Rx4Vz8Wn1Cy5Ht3Kb6Jg!2026"
        wrong_token = "Wrong9#Lm2Pq7Rx4Vz8Wn1Cy5Ht3Kb6Jg!2026"
        active_settings = active_settings.model_copy(
            update={"SUPER_ADMIN_BOOTSTRAP_TOKEN": strong_token}
        )

        with caplog.at_level(logging.INFO):
            # Missing header -> 403
            missing_resp = client.post("/api/v1/auth/bootstrap-super-admin", json=payload)
            assert missing_resp.status_code == 403

            # Wrong header -> 403 (counts toward bootstrap rate limit)
            for _ in range(3):
                bad_resp = client.post(
                    "/api/v1/auth/bootstrap-super-admin",
                    headers={"X-Bootstrap-Token": wrong_token},
                    json=payload,
                )
                assert bad_resp.status_code == 403

            # 5th attempt hits BOOTSTRAP_RATE_LIMIT_MAX_ATTEMPTS=4 -> 429
            throttled_resp = client.post(
                "/api/v1/auth/bootstrap-super-admin",
                headers={"X-Bootstrap-Token": strong_token},
                json=payload,
            )
            assert throttled_resp.status_code == 429
            assert int(throttled_resp.headers["retry-after"]) >= 1

            # Reset limiter, check short password validation never echoes password
            bootstrap_rate_limiter.reset()
            short_pw = "Short123"
            weak_pw_resp = client.post(
                "/api/v1/auth/bootstrap-super-admin",
                headers={"X-Bootstrap-Token": strong_token},
                json={**payload, "password": short_pw},
            )
            assert weak_pw_resp.status_code == 422
            assert short_pw not in weak_pw_resp.text

            # Valid initialization succeeds -> 201
            ok_resp = client.post(
                "/api/v1/auth/bootstrap-super-admin",
                headers={"X-Bootstrap-Token": strong_token},
                json=payload,
            )
            assert ok_resp.status_code == 201, ok_resp.text
            created = ok_resp.json()
            assert created["email"] == "first.superadmin@referrix-health.org"
            assert created["role"] == "SUPER_ADMIN"
            assert "password" not in created
            assert "hashed_password" not in created
            assert strong_token not in ok_resp.text

            # Login with created Super Admin immediately works
            login_resp = client.post(
                "/api/v1/auth/login",
                json={"email": "first.superadmin@referrix-health.org", "password": secret_password},
            )
            assert login_resp.status_code == 200

            # Duplicate attempt (even with different email) is blocked -> 409
            dup_resp = client.post(
                "/api/v1/auth/bootstrap-super-admin",
                headers={"X-Bootstrap-Token": strong_token},
                json={
                    "email": "second.admin@referrix-health.org",
                    "full_name": "Unauthorized Second Admin",
                    "password": "AnotherStrongPass!2026",
                },
            )
            assert dup_resp.status_code == 409

            # Same-email re-bootstrap cannot overwrite or modify existing Super Admin -> 409
            overwrite_resp = client.post(
                "/api/v1/auth/bootstrap-super-admin",
                headers={"X-Bootstrap-Token": strong_token},
                json={
                    "email": "first.superadmin@referrix-health.org",
                    "full_name": "Tampered Name",
                    "password": "TamperedNewPassword!2026",
                },
            )
            assert overwrite_resp.status_code == 409

        # Ensure original credentials remain untouched
        relogin = client.post(
            "/api/v1/auth/login",
            json={"email": "first.superadmin@referrix-health.org", "password": secret_password},
        )
        assert relogin.status_code == 200

        # Ensure zero secrets appear in logs or audit logs
        log_blob = "\n".join(rec.getMessage() for rec in caplog.records)
        assert strong_token not in log_blob
        assert wrong_token not in log_blob
        assert secret_password not in log_blob

        audits = list(db_session.scalars(select(AuditLog)).all())
        audit_actions = {a.action for a in audits}
        assert "SUPER_ADMIN_BOOTSTRAP_DENIED" in audit_actions
        assert "SUPER_ADMIN_INITIALIZED" in audit_actions
        serialized_audits = json.dumps([a.details for a in audits])
        assert strong_token not in serialized_audits
        assert wrong_token not in serialized_audits
        assert secret_password not in serialized_audits

        super_admin_count = db_session.scalar(
            select(func.count(User.id)).where(User.role == UserRole.SUPER_ADMIN)
        )
        assert super_admin_count == 1
    finally:
        bootstrap_rate_limiter.reset()
        dispose_engine()


def test_super_admin_bootstrap_concurrent_requests_atomic(
    test_database_url: str,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify two simultaneous bootstrap requests with distinct emails never create two Super Admins."""
    bootstrap_rate_limiter.reset()
    dispose_engine()

    strong_token = "ConcBoot9#Lm2Pq7Rx4Vz8Wn1Cy5Ht3Kb6Jg!26"
    test_settings = Settings(
        _env_file=None,
        DATABASE_URL=test_database_url,
        TEST_DATABASE_URL=test_database_url,
        JWT_SECRET_KEY=TEST_JWT_SECRET,
        JWT_ALGORITHM="HS256",
        ACCESS_TOKEN_EXPIRE_MINUTES=30,
        SUPER_ADMIN_BOOTSTRAP_TOKEN=strong_token,
        BOOTSTRAP_RATE_LIMIT_MAX_ATTEMPTS=10,
    )
    monkeypatch.setattr("app.core.config.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.core.security.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.services.auth_service.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.db.session.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.api.v1.endpoints.auth.get_settings", lambda: test_settings)
    init_engine(test_settings)

    barrier = threading.Barrier(2)

    try:
        with TestClient(app) as concurrent_client:
            def _fire(idx: int) -> int:
                barrier.wait(timeout=10)
                resp = concurrent_client.post(
                    "/api/v1/auth/bootstrap-super-admin",
                    headers={"X-Bootstrap-Token": strong_token},
                    json={
                        "email": f"concurrent.admin{idx}@referrix-health.org",
                        "full_name": f"Concurrent Admin {idx}",
                        "password": f"ConcurrentStrongPass{idx}!2026",
                    },
                )
                return resp.status_code

            with ThreadPoolExecutor(max_workers=2) as pool:
                f1 = pool.submit(_fire, 1)
                f2 = pool.submit(_fire, 2)
                statuses = sorted([f1.result(timeout=20), f2.result(timeout=20)])

        assert statuses == [201, 409]

        db_session.expire_all()
        super_admin_count = db_session.scalar(
            select(func.count(User.id)).where(User.role == UserRole.SUPER_ADMIN)
        )
        assert super_admin_count == 1
    finally:
        bootstrap_rate_limiter.reset()
        dispose_engine()


def test_super_admin_bootstrap_config_and_rate_limiter_unit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify bootstrap config fail-closed rules and endpoint guards without requiring PostgreSQL."""
    bootstrap_rate_limiter.reset()
    try:
        assert Settings(_env_file=None, SUPER_ADMIN_BOOTSTRAP_TOKEN=None).is_super_admin_bootstrap_enabled is False
        assert Settings(_env_file=None, SUPER_ADMIN_BOOTSTRAP_TOKEN="short-token").is_super_admin_bootstrap_enabled is False
        assert (
            Settings(
                _env_file=None,
                SUPER_ADMIN_BOOTSTRAP_TOKEN="replace-with-a-random-minimum-32-character-secret",
            ).is_super_admin_bootstrap_enabled
            is False
        )
        assert (
            Settings(
                _env_file=None,
                SUPER_ADMIN_BOOTSTRAP_TOKEN="referrix-local-dev-bootstrap-secret-32-chars",
            ).is_super_admin_bootstrap_enabled
            is False
        )
        assert (
            Settings(
                _env_file=None,
                SUPER_ADMIN_BOOTSTRAP_TOKEN="zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz",
            ).is_super_admin_bootstrap_enabled
            is False
        )

        strong_token = "UnitBoot9#Lm2Pq7Rx4Vz8Wn1Cy5Ht3Kb6Jg!26"
        enabled_cfg = Settings(
            _env_file=None,
            JWT_SECRET_KEY=TEST_JWT_SECRET,
            SUPER_ADMIN_BOOTSTRAP_TOKEN=strong_token,
            BOOTSTRAP_RATE_LIMIT_MAX_ATTEMPTS=3,
        )
        assert enabled_cfg.is_super_admin_bootstrap_enabled is True
        assert enabled_cfg.effective_super_admin_bootstrap_token == strong_token

        from app.db.session import get_db

        class _NoopSession:
            def get_bind(self):
                return None

            def scalar(self, _stmt):
                return None

            def add(self, _obj) -> None:
                pass

            def flush(self) -> None:
                pass

            def commit(self) -> None:
                pass

            def rollback(self) -> None:
                pass

        app.dependency_overrides[get_db] = lambda: _NoopSession()
        client = TestClient(app)

        disabled_cfg = enabled_cfg.model_copy(update={"SUPER_ADMIN_BOOTSTRAP_TOKEN": None})
        monkeypatch.setattr("app.api.v1.endpoints.auth.get_settings", lambda: disabled_cfg)
        payload = {
            "email": "unit.admin@referrix-health.org",
            "full_name": "Unit Admin",
            "password": "UnitStrongPass!2026",
        }
        assert client.post("/api/v1/auth/bootstrap-super-admin", json=payload).status_code == 404

        monkeypatch.setattr("app.api.v1.endpoints.auth.get_settings", lambda: enabled_cfg)
        short_pw = "Short123"
        weak_pw_resp = client.post(
            "/api/v1/auth/bootstrap-super-admin",
            headers={"X-Bootstrap-Token": strong_token},
            json={**payload, "password": short_pw},
        )
        assert weak_pw_resp.status_code == 422
        assert short_pw not in weak_pw_resp.text

        assert client.post("/api/v1/auth/bootstrap-super-admin", json=payload).status_code == 403
        assert (
            client.post(
                "/api/v1/auth/bootstrap-super-admin",
                headers={"X-Bootstrap-Token": "WrongToken9#Lm2Pq7Rx4Vz8Wn1Cy5Ht3Kb6Jg!"},
                json=payload,
            ).status_code
            == 403
        )
        throttled = client.post(
            "/api/v1/auth/bootstrap-super-admin",
            headers={"X-Bootstrap-Token": strong_token},
            json=payload,
        )
        assert throttled.status_code == 429
        assert int(throttled.headers["retry-after"]) >= 1
    finally:
        app.dependency_overrides.clear()
        bootstrap_rate_limiter.reset()



