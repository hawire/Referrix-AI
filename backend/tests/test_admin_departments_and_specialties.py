"""Phase 4 Step 2 tests for Super Admin department and specialty management."""

import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.seed import seed_hospitals
from app.db.session import dispose_engine, init_engine
from app.main import app
from app.models import (
    AuditLog,
    Hospital,
    HospitalLiaisonAssignment,
    HospitalResource,
    LiaisonRole,
    ResourceAvailabilityStatus,
    ResourceType,
    UserRole,
    VerificationStatus,
)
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
        email="taxonomy.admin@referrix-health.org",
        full_name="Taxonomy Network Admin",
        password="AdminStrongPass!2026",
    )
    db_session.commit()
    resp = api_client.post(
        "/api/v1/auth/login",
        json={"email": "taxonomy.admin@referrix-health.org", "password": "AdminStrongPass!2026"},
    )
    assert resp.status_code == 200
    return resp.json()["access_token"]


def test_specialty_crud_search_filter_status_and_audit_logs(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Verify full specialty catalog lifecycle, search/filtering, validation, and auditing."""
    admin_token = _bootstrap_admin_and_seed(api_client, db_session)

    # 1. Create specialties (code normalized uppercase)
    card_resp = api_client.post(
        "/api/v1/admin/specialties",
        headers=_auth_header(admin_token),
        json={
            "code": "card-icu",
            "name": "Cardiology & Critical Care",
            "category": "Medical",
            "description": "Acute cardiac and intensive care services.",
        },
    )
    assert card_resp.status_code == 201
    card = card_resp.json()
    assert card["code"] == "CARD-ICU"
    assert card["name"] == "Cardiology & Critical Care"
    assert card["category"] == "Medical"
    assert card["is_active"] is True
    assert card["department_count"] == 0

    neuro_resp = api_client.post(
        "/api/v1/admin/specialties",
        headers=_auth_header(admin_token),
        json={
            "code": "neuro",
            "name": "Neurosurgery",
            "category": "Surgical",
        },
    )
    assert neuro_resp.status_code == 201

    # 2. Duplicate code & name prevention (case-insensitive) -> 409
    assert (
        api_client.post(
            "/api/v1/admin/specialties",
            headers=_auth_header(admin_token),
            json={"code": "CARD-ICU", "name": "Different Cardiology Name"},
        ).status_code
        == 409
    )
    assert (
        api_client.post(
            "/api/v1/admin/specialties",
            headers=_auth_header(admin_token),
            json={"code": "UNIQUE-SPEC", "name": "neurosurgery"},
        ).status_code
        == 409
    )

    # 3. Validation checks (422) and missing specialty (404)
    assert (
        api_client.post(
            "/api/v1/admin/specialties",
            headers=_auth_header(admin_token),
            json={"code": "bad code!", "name": "Valid Specialty"},
        ).status_code
        == 422
    )
    assert (
        api_client.get(
            f"/api/v1/admin/specialties/{uuid.uuid4()}",
            headers=_auth_header(admin_token),
        ).status_code
        == 404
    )

    # 4. List, search, and filter specialties
    all_resp = api_client.get("/api/v1/admin/specialties", headers=_auth_header(admin_token))
    assert all_resp.status_code == 200
    assert [s["code"] for s in all_resp.json()] == ["CARD-ICU", "NEURO"]

    q_resp = api_client.get(
        "/api/v1/admin/specialties?q=neuro",
        headers=_auth_header(admin_token),
    )
    assert [s["code"] for s in q_resp.json()] == ["NEURO"]

    cat_resp = api_client.get(
        "/api/v1/admin/specialties?category=surgical",
        headers=_auth_header(admin_token),
    )
    assert [s["code"] for s in cat_resp.json()] == ["NEURO"]

    # 5. Retrieve and update specialty (including clearing optional description)
    card_id = card["id"]
    detail_resp = api_client.get(
        f"/api/v1/admin/specialties/{card_id}",
        headers=_auth_header(admin_token),
    )
    assert detail_resp.status_code == 200
    assert detail_resp.json()["description"] == "Acute cardiac and intensive care services."

    patch_resp = api_client.patch(
        f"/api/v1/admin/specialties/{card_id}",
        headers=_auth_header(admin_token),
        json={"name": "Interventional Cardiology", "description": ""},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["name"] == "Interventional Cardiology"
    assert patch_resp.json()["description"] is None
    assert patch_resp.json()["code"] == "CARD-ICU"

    # Reject explicit null on non-nullable fields
    assert (
        api_client.patch(
            f"/api/v1/admin/specialties/{card_id}",
            headers=_auth_header(admin_token),
            json={"name": None},
        ).status_code
        == 422
    )

    # 6. Deactivate & reactivate specialty (no DELETE allowed -> 405)
    assert (
        api_client.delete(
            f"/api/v1/admin/specialties/{card_id}",
            headers=_auth_header(admin_token),
        ).status_code
        == 405
    )

    deact = api_client.patch(
        f"/api/v1/admin/specialties/{card_id}/status",
        headers=_auth_header(admin_token),
        json={"is_active": False},
    )
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False

    inactive_list = api_client.get(
        "/api/v1/admin/specialties?is_active=false",
        headers=_auth_header(admin_token),
    )
    assert [s["id"] for s in inactive_list.json()] == [card_id]

    react = api_client.patch(
        f"/api/v1/admin/specialties/{card_id}/status",
        headers=_auth_header(admin_token),
        json={"is_active": True},
    )
    assert react.status_code == 200
    assert react.json()["is_active"] is True

    # 7. Audit log verification
    actions = set(db_session.scalars(select(AuditLog.action)).all())
    assert {
        "SPECIALTY_CREATED",
        "SPECIALTY_UPDATED",
        "SPECIALTY_DEACTIVATED",
        "SPECIALTY_ACTIVATED",
    }.issubset(actions)


def test_department_crud_specialty_association_cross_hospital_and_rbac(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Verify hospital department CRUD, specialty links, isolation, historical preservation, and RBAC."""
    admin_token = _bootstrap_admin_and_seed(api_client, db_session)

    tash = db_session.scalar(select(Hospital).where(Hospital.code == "TASH"))
    uog = db_session.scalar(select(Hospital).where(Hospital.code == "UOG-CSH"))
    assert tash is not None and uog is not None

    # Create two specialties
    card_id = api_client.post(
        "/api/v1/admin/specialties",
        headers=_auth_header(admin_token),
        json={"code": "CARD", "name": "Cardiology", "category": "Medical"},
    ).json()["id"]
    icu_id = api_client.post(
        "/api/v1/admin/specialties",
        headers=_auth_header(admin_token),
        json={"code": "ICU", "name": "Critical Care ICU", "category": "Critical Care"},
    ).json()["id"]

    # 1. Create department WITH specialty in TASH and WITHOUT specialty in TASH
    tash_card_resp = api_client.post(
        f"/api/v1/admin/hospitals/{tash.id}/departments",
        headers=_auth_header(admin_token),
        json={
            "name": "Cardiology & CCU",
            "code": "ccu-01",
            "specialty_id": card_id,
            "description": "Coronary care unit.",
        },
    )
    assert tash_card_resp.status_code == 201
    tash_card = tash_card_resp.json()
    assert tash_card["hospital_id"] == str(tash.id)
    assert tash_card["code"] == "CCU-01"
    assert tash_card["specialty_id"] == card_id
    assert tash_card["specialty"]["code"] == "CARD"
    assert tash_card["is_active"] is True
    assert tash_card["is_demo_data"] is False

    tash_emer_resp = api_client.post(
        f"/api/v1/admin/hospitals/{tash.id}/departments",
        headers=_auth_header(admin_token),
        json={"name": "Emergency Medicine", "code": "   "},
    )
    assert tash_emer_resp.status_code == 201
    tash_emer = tash_emer_resp.json()
    assert tash_emer["code"] is None
    assert tash_emer["specialty_id"] is None
    assert tash_emer["specialty"] is None

    # Same department name & code ARE allowed in another hospital (UOG-CSH)
    uog_card_resp = api_client.post(
        f"/api/v1/admin/hospitals/{uog.id}/departments",
        headers=_auth_header(admin_token),
        json={
            "name": "Cardiology & CCU",
            "code": "CCU-01",
            "specialty_id": card_id,
        },
    )
    assert uog_card_resp.status_code == 201
    uog_card = uog_card_resp.json()

    # Duplicate department name or code within the SAME hospital -> 409
    assert (
        api_client.post(
            f"/api/v1/admin/hospitals/{tash.id}/departments",
            headers=_auth_header(admin_token),
            json={"name": "cardiology & ccu", "code": "ALT-01"},
        ).status_code
        == 409
    )
    assert (
        api_client.post(
            f"/api/v1/admin/hospitals/{tash.id}/departments",
            headers=_auth_header(admin_token),
            json={"name": "Alternate CCU", "code": "ccu-01"},
        ).status_code
        == 409
    )

    # Confirm aggregate counts on hospital and specialty reflect departments
    tash_detail = api_client.get(
        f"/api/v1/admin/hospitals/{tash.id}",
        headers=_auth_header(admin_token),
    ).json()
    assert tash_detail["department_count"] == 2
    assert (
        api_client.get(
            f"/api/v1/admin/specialties/{card_id}",
            headers=_auth_header(admin_token),
        ).json()["department_count"]
        == 2
    )

    # 2. List, search, and filter departments scoped strictly to TASH
    tash_list = api_client.get(
        f"/api/v1/admin/hospitals/{tash.id}/departments",
        headers=_auth_header(admin_token),
    ).json()
    assert [d["name"] for d in tash_list] == ["Cardiology & CCU", "Emergency Medicine"]

    q_by_spec = api_client.get(
        f"/api/v1/admin/hospitals/{tash.id}/departments?q=cardiology",
        headers=_auth_header(admin_token),
    ).json()
    assert [d["id"] for d in q_by_spec] == [tash_card["id"]]

    by_spec_id = api_client.get(
        f"/api/v1/admin/hospitals/{tash.id}/departments?specialty_id={card_id}",
        headers=_auth_header(admin_token),
    ).json()
    assert [d["id"] for d in by_spec_id] == [tash_card["id"]]

    # 3. Associate unlinked department, swap specialty, and disassociate
    emer_id = tash_emer["id"]
    linked_emer = api_client.patch(
        f"/api/v1/admin/hospitals/{tash.id}/departments/{emer_id}",
        headers=_auth_header(admin_token),
        json={"specialty_id": icu_id, "code": "emer-01"},
    )
    assert linked_emer.status_code == 200
    assert linked_emer.json()["specialty_id"] == icu_id
    assert linked_emer.json()["specialty"]["code"] == "ICU"
    assert linked_emer.json()["code"] == "EMER-01"

    # Re-assigning specialty updates nested specialty & counts immediately
    swapped_card = api_client.patch(
        f"/api/v1/admin/hospitals/{tash.id}/departments/{tash_card['id']}",
        headers=_auth_header(admin_token),
        json={"specialty_id": icu_id},
    )
    assert swapped_card.status_code == 200
    assert swapped_card.json()["specialty_id"] == icu_id
    assert swapped_card.json()["specialty"]["code"] == "ICU"
    assert (
        api_client.get(
            f"/api/v1/admin/specialties/{card_id}",
            headers=_auth_header(admin_token),
        ).json()["department_count"]
        == 1
    )
    assert (
        api_client.get(
            f"/api/v1/admin/specialties/{icu_id}",
            headers=_auth_header(admin_token),
        ).json()["department_count"]
        == 2
    )

    # Disassociate specialty while editing text
    cleared = api_client.patch(
        f"/api/v1/admin/hospitals/{tash.id}/departments/{emer_id}",
        headers=_auth_header(admin_token),
        json={"specialty_id": None, "description": ""},
    )
    assert cleared.status_code == 200
    assert cleared.json()["specialty_id"] is None
    assert cleared.json()["specialty"] is None

    # 4. Deactivating a specialty blocks NEW association (409) but preserves EXISTING link
    api_client.patch(
        f"/api/v1/admin/specialties/{icu_id}/status",
        headers=_auth_header(admin_token),
        json={"is_active": False},
    )
    assert (
        api_client.post(
            f"/api/v1/admin/hospitals/{uog.id}/departments",
            headers=_auth_header(admin_token),
            json={"name": "Surgical ICU", "specialty_id": icu_id},
        ).status_code
        == 409
    )
    assert (
        api_client.patch(
            f"/api/v1/admin/hospitals/{tash.id}/departments/{emer_id}",
            headers=_auth_header(admin_token),
            json={"specialty_id": icu_id},
        ).status_code
        == 409
    )
    # Updating existing department already linked to deactivated specialty still succeeds and preserves relationship
    preserved_edit = api_client.patch(
        f"/api/v1/admin/hospitals/{tash.id}/departments/{tash_card['id']}",
        headers=_auth_header(admin_token),
        json={"description": "Updated CCU/ICU notes."},
    )
    assert preserved_edit.status_code == 200
    assert preserved_edit.json()["specialty_id"] == icu_id
    assert preserved_edit.json()["description"] == "Updated CCU/ICU notes."

    # 5. Invalid hospital / department / specialty IDs & cross-hospital protection
    missing_id = uuid.uuid4()
    assert (
        api_client.get(
            f"/api/v1/admin/hospitals/{missing_id}/departments",
            headers=_auth_header(admin_token),
        ).status_code
        == 404
    )
    assert (
        api_client.post(
            f"/api/v1/admin/hospitals/{missing_id}/departments",
            headers=_auth_header(admin_token),
            json={"name": "Orphan Department"},
        ).status_code
        == 404
    )
    assert (
        api_client.post(
            f"/api/v1/admin/hospitals/{tash.id}/departments",
            headers=_auth_header(admin_token),
            json={"name": "Bad Spec Dept", "specialty_id": str(missing_id)},
        ).status_code
        == 404
    )
    assert (
        api_client.get(
            f"/api/v1/admin/hospitals/{tash.id}/departments/{missing_id}",
            headers=_auth_header(admin_token),
        ).status_code
        == 404
    )

    # Cross-hospital attempts: access/edit/status UOG's department through TASH URL -> 404
    assert (
        api_client.get(
            f"/api/v1/admin/hospitals/{tash.id}/departments/{uog_card['id']}",
            headers=_auth_header(admin_token),
        ).status_code
        == 404
    )
    assert (
        api_client.patch(
            f"/api/v1/admin/hospitals/{tash.id}/departments/{uog_card['id']}",
            headers=_auth_header(admin_token),
            json={"name": "Tampered Cross Hospital"},
        ).status_code
        == 404
    )
    assert (
        api_client.patch(
            f"/api/v1/admin/hospitals/{tash.id}/departments/{uog_card['id']}/status",
            headers=_auth_header(admin_token),
            json={"is_active": False},
        ).status_code
        == 404
    )

    # 6. Historical references + deactivation + DELETE forbidden (405)
    liaison_resp = api_client.post(
        "/api/v1/admin/users",
        headers=_auth_header(admin_token),
        json={
            "email": "ccu.liaison@tash-health.org",
            "full_name": "TASH CCU Liaison",
            "password": "LiaisonPass!2026",
            "role": UserRole.RECEIVING_LIAISON.value,
            "primary_hospital_id": str(tash.id),
            "create_primary_assignment": False,
        },
    )
    assert liaison_resp.status_code == 201
    liaison_id = liaison_resp.json()["id"]

    assign_resp = api_client.post(
        f"/api/v1/admin/users/{liaison_id}/assignments",
        headers=_auth_header(admin_token),
        json={
            "hospital_id": str(tash.id),
            "department_id": tash_card["id"],
            "liaison_role": LiaisonRole.RECEIVING.value,
            "is_primary": True,
        },
    )
    assert assign_resp.status_code == 201

    db_session.add(
        HospitalResource(
            hospital_id=tash.id,
            department_id=uuid.UUID(tash_card["id"]),
            specialty_id=uuid.UUID(icu_id),
            resource_type=ResourceType.ICU_BED,
            name="Adult Cardiac ICU Bed",
            total_capacity=6,
            available_capacity=2,
            availability_status=ResourceAvailabilityStatus.AVAILABLE,
            verification_status=VerificationStatus.VERIFIED,
            is_demo_data=False,
        )
    )
    db_session.commit()

    # DELETE not exposed (405)
    assert (
        api_client.delete(
            f"/api/v1/admin/hospitals/{tash.id}/departments/{tash_card['id']}",
            headers=_auth_header(admin_token),
        ).status_code
        == 405
    )

    # Deactivate and reactivate department; historical counts remain linked and preserved
    deact_dept = api_client.patch(
        f"/api/v1/admin/hospitals/{tash.id}/departments/{tash_card['id']}/status",
        headers=_auth_header(admin_token),
        json={"is_active": False},
    )
    assert deact_dept.status_code == 200
    assert deact_dept.json()["is_active"] is False
    assert deact_dept.json()["active_liaison_count"] == 1
    assert deact_dept.json()["resource_count"] == 1

    inactive_depts = api_client.get(
        f"/api/v1/admin/hospitals/{tash.id}/departments?is_active=false",
        headers=_auth_header(admin_token),
    ).json()
    assert [d["id"] for d in inactive_depts] == [tash_card["id"]]

    react_dept = api_client.patch(
        f"/api/v1/admin/hospitals/{tash.id}/departments/{tash_card['id']}/status",
        headers=_auth_header(admin_token),
        json={"is_active": True},
    )
    assert react_dept.status_code == 200
    assert react_dept.json()["is_active"] is True

    # Confirm assignment still points cleanly to the department & hospital
    persisted_assignment = db_session.scalar(
        select(HospitalLiaisonAssignment).where(
            HospitalLiaisonAssignment.department_id == uuid.UUID(tash_card["id"])
        )
    )
    assert persisted_assignment is not None
    assert persisted_assignment.hospital_id == tash.id

    # 7. Audit log verification for department lifecycle
    actions = set(db_session.scalars(select(AuditLog.action)).all())
    assert {
        "DEPARTMENT_CREATED",
        "DEPARTMENT_UPDATED",
        "DEPARTMENT_DEACTIVATED",
        "DEPARTMENT_ACTIVATED",
    }.issubset(actions)

    # 8. Unauthorized (401) and non-admin Liaison (403) enforcement
    liaison_token = api_client.post(
        "/api/v1/auth/login",
        json={"email": "ccu.liaison@tash-health.org", "password": "LiaisonPass!2026"},
    ).json()["access_token"]

    protected_calls = [
        ("GET", "/api/v1/admin/specialties", None),
        ("POST", "/api/v1/admin/specialties", {"code": "XRAY", "name": "Radiology"}),
        ("GET", f"/api/v1/admin/specialties/{card_id}", None),
        ("PATCH", f"/api/v1/admin/specialties/{card_id}", {"name": "Blocked"}),
        ("PATCH", f"/api/v1/admin/specialties/{card_id}/status", {"is_active": False}),
        ("GET", f"/api/v1/admin/hospitals/{tash.id}/departments", None),
        ("POST", f"/api/v1/admin/hospitals/{tash.id}/departments", {"name": "Blocked Dept"}),
        ("GET", f"/api/v1/admin/hospitals/{tash.id}/departments/{tash_card['id']}", None),
        ("PATCH", f"/api/v1/admin/hospitals/{tash.id}/departments/{tash_card['id']}", {"name": "Blocked"}),
        ("PATCH", f"/api/v1/admin/hospitals/{tash.id}/departments/{tash_card['id']}/status", {"is_active": False}),
    ]
    for method, url, body in protected_calls:
        unauth_resp = api_client.request(method, url, json=body)
        assert unauth_resp.status_code == 401
        forbid_resp = api_client.request(
            method, url, json=body, headers=_auth_header(liaison_token)
        )
        assert forbid_resp.status_code == 403
