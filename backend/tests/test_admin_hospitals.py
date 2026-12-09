"""Phase 4 Step 1 tests for Super Admin hospital registration, search, update, and status."""

import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.seed import seed_hospitals
from app.db.session import dispose_engine, init_engine
from app.main import app
from app.models import AuditLog, DataOrigin, Hospital, UserRole
from app.services.user_service import create_initial_super_admin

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


def _bootstrap_admin_and_seed(api_client: TestClient, db_session: Session) -> str:
    seed_hospitals(db_session)
    create_initial_super_admin(
        db_session,
        email="hosp.admin@referrix-health.org",
        full_name="Hospital Network Admin",
        password="AdminStrongPass!2026",
    )
    db_session.commit()
    resp = api_client.post(
        "/api/v1/auth/login",
        json={"email": "hosp.admin@referrix-health.org", "password": "AdminStrongPass!2026"},
    )
    assert resp.status_code == 200
    return resp.json()["access_token"]


def test_admin_hospital_crud_search_filter_and_audit_logs(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Verify Super Admin can register, list, search, filter, retrieve, edit, and toggle hospitals."""
    admin_token = _bootstrap_admin_and_seed(api_client, db_session)

    # 1. List seeded hospitals
    list_resp = api_client.get("/api/v1/admin/hospitals", headers=_auth_header(admin_token))
    assert list_resp.status_code == 200
    seeded = list_resp.json()
    assert len(seeded) == 5
    assert all(item["is_demo_seed"] is True for item in seeded)

    # 2. Register a new hospital (code normalized uppercase)
    create_resp = api_client.post(
        "/api/v1/admin/hospitals",
        headers=_auth_header(admin_token),
        json={
            "code": "st-paul-millennium",
            "name": "St. Paul's Hospital Millennium Medical College",
            "city": "Addis Ababa",
            "region": "Addis Ababa",
            "address": "Gulele Sub-City",
            "facility_level": "Specialized Referral Hospital",
            "contact_phone": "+251112750125",
            "contact_email": "Liaison@sphmmc-health.org",
            "notes": "Tertiary referral partner.",
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["code"] == "ST-PAUL-MILLENNIUM"
    assert created["contact_email"] == "liaison@sphmmc-health.org"
    assert created["is_demo_seed"] is False
    assert created["data_origin"] == DataOrigin.ADMIN_REGISTERED.value
    assert created["is_active"] is True
    assert created["department_count"] == 0
    assert created["active_liaison_count"] == 0

    hospital_id = created["id"]

    # 3. Search & filter hospitals
    q_resp = api_client.get(
        "/api/v1/admin/hospitals?q=gondar",
        headers=_auth_header(admin_token),
    )
    assert q_resp.status_code == 200
    assert [h["code"] for h in q_resp.json()] == ["UOG-CSH"]

    city_resp = api_client.get(
        "/api/v1/admin/hospitals?city=Addis%20Ababa&data_origin=ADMIN_REGISTERED",
        headers=_auth_header(admin_token),
    )
    assert city_resp.status_code == 200
    assert [h["code"] for h in city_resp.json()] == ["ST-PAUL-MILLENNIUM"]

    # 4. Retrieve single hospital detail
    detail_resp = api_client.get(
        f"/api/v1/admin/hospitals/{hospital_id}",
        headers=_auth_header(admin_token),
    )
    assert detail_resp.status_code == 200
    assert detail_resp.json()["address"] == "Gulele Sub-City"

    # 5. Edit hospital metadata (partial update + clearing optional notes)
    patch_resp = api_client.patch(
        f"/api/v1/admin/hospitals/{hospital_id}",
        headers=_auth_header(admin_token),
        json={
            "facility_level": "Comprehensive Specialized Teaching Hospital",
            "notes": "",
            "contact_phone": "+251112759999",
        },
    )
    assert patch_resp.status_code == 200
    updated = patch_resp.json()
    assert updated["facility_level"] == "Comprehensive Specialized Teaching Hospital"
    assert updated["notes"] is None
    assert updated["contact_phone"] == "+251112759999"
    assert updated["city"] == "Addis Ababa"

    # 6. Deactivate and reactivate hospital
    deact_resp = api_client.patch(
        f"/api/v1/admin/hospitals/{hospital_id}/status",
        headers=_auth_header(admin_token),
        json={"is_active": False},
    )
    assert deact_resp.status_code == 200
    assert deact_resp.json()["is_active"] is False

    inactive_filter = api_client.get(
        "/api/v1/admin/hospitals?is_active=false",
        headers=_auth_header(admin_token),
    )
    assert [h["id"] for h in inactive_filter.json()] == [hospital_id]

    react_resp = api_client.patch(
        f"/api/v1/admin/hospitals/{hospital_id}/status",
        headers=_auth_header(admin_token),
        json={"is_active": True},
    )
    assert react_resp.status_code == 200
    assert react_resp.json()["is_active"] is True

    # 7. Verify all audit actions recorded
    actions = set(db_session.scalars(select(AuditLog.action)).all())
    assert {"HOSPITAL_CREATED", "HOSPITAL_UPDATED", "HOSPITAL_DEACTIVATED", "HOSPITAL_ACTIVATED"}.issubset(
        actions
    )


def test_admin_hospital_validation_conflicts_and_rbac(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Verify duplicate rejection, validation errors, 404s, and non-admin 401/403 enforcement."""
    admin_token = _bootstrap_admin_and_seed(api_client, db_session)

    # Duplicate code (case-insensitive against seeded UOG-CSH) -> 409
    dup_code = api_client.post(
        "/api/v1/admin/hospitals",
        headers=_auth_header(admin_token),
        json={"code": "uog-csh", "name": "Different Hospital Name", "city": "Gondar"},
    )
    assert dup_code.status_code == 409

    # Duplicate name (case-insensitive) -> 409
    dup_name = api_client.post(
        "/api/v1/admin/hospitals",
        headers=_auth_header(admin_token),
        json={
            "code": "UNIQUE-CODE-1",
            "name": "tikur anbessa specialized hospital",
            "city": "Addis Ababa",
        },
    )
    assert dup_name.status_code == 409

    # Invalid hospital code format -> 422
    bad_code = api_client.post(
        "/api/v1/admin/hospitals",
        headers=_auth_header(admin_token),
        json={"code": "bad code!", "name": "Valid Name", "city": "Bahir Dar"},
    )
    assert bad_code.status_code == 422

    # Non-existent hospital -> 404
    missing_id = uuid.uuid4()
    assert (
        api_client.get(
            f"/api/v1/admin/hospitals/{missing_id}", headers=_auth_header(admin_token)
        ).status_code
        == 404
    )
    assert (
        api_client.patch(
            f"/api/v1/admin/hospitals/{missing_id}",
            headers=_auth_header(admin_token),
            json={"city": "Adama"},
        ).status_code
        == 404
    )

    # Create a Referring Liaison and confirm 401/403 on all Super Admin hospital endpoints
    seeded_hospital = db_session.scalar(select(Hospital).where(Hospital.code == "UOG-CSH"))
    assert seeded_hospital is not None

    create_liaison = api_client.post(
        "/api/v1/admin/users",
        headers=_auth_header(admin_token),
        json={
            "email": "hosp.liaison@gondar-hospital.org",
            "full_name": "Gondar Liaison",
            "password": "LiaisonPass!2026",
            "role": UserRole.REFERRING_LIAISON.value,
            "primary_hospital_id": str(seeded_hospital.id),
        },
    )
    assert create_liaison.status_code == 201

    liaison_token = api_client.post(
        "/api/v1/auth/login",
        json={"email": "hosp.liaison@gondar-hospital.org", "password": "LiaisonPass!2026"},
    ).json()["access_token"]

    # Unauthenticated -> 401
    assert api_client.get("/api/v1/admin/hospitals").status_code == 401
    assert (
        api_client.post(
            "/api/v1/admin/hospitals",
            json={"code": "UNAUTH", "name": "Unauth Hospital", "city": "Gondar"},
        ).status_code
        == 401
    )

    # Liaison -> 403
    assert (
        api_client.get("/api/v1/admin/hospitals", headers=_auth_header(liaison_token)).status_code
        == 403
    )
    assert (
        api_client.post(
            "/api/v1/admin/hospitals",
            headers=_auth_header(liaison_token),
            json={"code": "FORBID", "name": "Forbidden Hospital", "city": "Gondar"},
        ).status_code
        == 403
    )
    assert (
        api_client.patch(
            f"/api/v1/admin/hospitals/{seeded_hospital.id}/status",
            headers=_auth_header(liaison_token),
            json={"is_active": False},
        ).status_code
        == 403
    )
