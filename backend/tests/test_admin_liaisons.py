"""Phase 4 Step 3 tests for Super Admin liaison and multi-hospital assignment management."""

import json
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.seed import seed_hospitals
from app.db.session import dispose_engine, init_engine
from app.main import app
from app.models import AuditLog, Hospital, HospitalLiaisonAssignment, LiaisonRole, UserRole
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


def _bootstrap_admin_and_seed(api_client: TestClient, db_session: Session) -> tuple[str, str]:
    seed_hospitals(db_session)
    admin = create_initial_super_admin(
        db_session,
        email="liaison.admin@referrix-health.org",
        full_name="Liaison Network Admin",
        password="AdminStrongPass!2026",
    )
    db_session.commit()
    resp = api_client.post(
        "/api/v1/auth/login",
        json={"email": "liaison.admin@referrix-health.org", "password": "AdminStrongPass!2026"},
    )
    assert resp.status_code == 200
    return resp.json()["access_token"], str(admin.id)


def test_liaison_listing_search_filters_profile_update_and_role_validation(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Verify liaison search, multi-hospital filtering, profile/role updates, and escalation blocks."""
    admin_token, admin_id = _bootstrap_admin_and_seed(api_client, db_session)

    hospitals = {
        h.code: h
        for h in db_session.scalars(select(Hospital).order_by(Hospital.code.asc())).all()
    }
    tash = hospitals["TASH"]
    uog = hospitals["UOG-CSH"]
    fh = hospitals["FH-CSH"]

    # Create active department at TASH
    tash_dept = api_client.post(
        f"/api/v1/admin/hospitals/{tash.id}/departments",
        headers=_auth_header(admin_token),
        json={"name": "Emergency Intake", "code": "EMER"},
    ).json()

    # Create Referring Liaison (primary at TASH + Emergency department) and Receiving Liaison (primary at FH-CSH)
    ref_resp = api_client.post(
        "/api/v1/admin/users",
        headers=_auth_header(admin_token),
        json={
            "email": "abebe.tadesse@tash-health.org",
            "full_name": "Dr. Abebe Tadesse",
            "password": "LiaisonStrong!2026",
            "role": UserRole.REFERRING_LIAISON.value,
            "phone": "+251911223344",
            "primary_hospital_id": str(tash.id),
            "primary_department_id": tash_dept["id"],
            "create_primary_assignment": True,
        },
    )
    assert ref_resp.status_code == 201
    ref_user = ref_resp.json()
    assert "hashed_password" not in json.dumps(ref_user)
    assert ref_user["liaison_assignments"][0]["department"]["id"] == tash_dept["id"]

    rec_resp = api_client.post(
        "/api/v1/admin/users",
        headers=_auth_header(admin_token),
        json={
            "email": "selam.bekele@felegehiwot-health.org",
            "full_name": "Selamawit Bekele",
            "password": "LiaisonStrong!2026",
            "role": UserRole.RECEIVING_LIAISON.value,
            "primary_hospital_id": str(fh.id),
            "create_primary_assignment": True,
        },
    )
    assert rec_resp.status_code == 201
    rec_user = rec_resp.json()

    # Add secondary hospital assignment (UOG-CSH) to Referring Liaison
    sec_assign = api_client.post(
        f"/api/v1/admin/users/{ref_user['id']}/assignments",
        headers=_auth_header(admin_token),
        json={
            "hospital_id": str(uog.id),
            "liaison_role": LiaisonRole.REFERRING.value,
            "is_primary": False,
        },
    )
    assert sec_assign.status_code == 201

    # 1. List all liaisons (excluding Super Admin with liaisons_only=true)
    all_liaisons = api_client.get(
        "/api/v1/admin/users?liaisons_only=true",
        headers=_auth_header(admin_token),
    ).json()
    assert {u["id"] for u in all_liaisons} == {ref_user["id"], rec_user["id"]}

    # Search by name and by email
    by_name = api_client.get(
        "/api/v1/admin/users?q=Selamawit&liaisons_only=true",
        headers=_auth_header(admin_token),
    ).json()
    assert [u["id"] for u in by_name] == [rec_user["id"]]

    by_email = api_client.get(
        "/api/v1/admin/users?q=tash-health.org&liaisons_only=true",
        headers=_auth_header(admin_token),
    ).json()
    assert [u["id"] for u in by_email] == [ref_user["id"]]

    # Filter by role & hospital including secondary hospital assignment (UOG-CSH)
    by_role = api_client.get(
        f"/api/v1/admin/users?role={UserRole.RECEIVING_LIAISON.value}",
        headers=_auth_header(admin_token),
    ).json()
    assert [u["id"] for u in by_role] == [rec_user["id"]]

    by_secondary_hospital = api_client.get(
        f"/api/v1/admin/users?hospital_id={uog.id}",
        headers=_auth_header(admin_token),
    ).json()
    assert [u["id"] for u in by_secondary_hospital] == [ref_user["id"]]

    # 2. Retrieve detailed profile (must never include secrets)
    detail_resp = api_client.get(
        f"/api/v1/admin/users/{ref_user['id']}",
        headers=_auth_header(admin_token),
    )
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert len(detail["liaison_assignments"]) == 2
    assert "hashed_password" not in json.dumps(detail)

    assert (
        api_client.get(
            f"/api/v1/admin/users/{uuid.uuid4()}",
            headers=_auth_header(admin_token),
        ).status_code
        == 404
    )

    # 3. Update liaison profile & change role between REFERRING_LIAISON and RECEIVING_LIAISON
    patch_resp = api_client.patch(
        f"/api/v1/admin/users/{ref_user['id']}",
        headers=_auth_header(admin_token),
        json={
            "full_name": "Dr. Abebe Tadesse Updated",
            "phone": "   ",
            "role": UserRole.RECEIVING_LIAISON.value,
        },
    )
    assert patch_resp.status_code == 200
    updated_user = patch_resp.json()
    assert updated_user["full_name"] == "Dr. Abebe Tadesse Updated"
    assert updated_user["phone"] is None
    assert updated_user["role"] == UserRole.RECEIVING_LIAISON.value

    # Duplicate email conflict -> 409; invalid blank/null inputs -> 422
    assert (
        api_client.patch(
            f"/api/v1/admin/users/{ref_user['id']}",
            headers=_auth_header(admin_token),
            json={"email": "SELAM.BEKELE@felegehiwot-health.org"},
        ).status_code
        == 409
    )
    assert (
        api_client.patch(
            f"/api/v1/admin/users/{ref_user['id']}",
            headers=_auth_header(admin_token),
            json={"full_name": "  "},
        ).status_code
        == 422
    )
    assert (
        api_client.patch(
            f"/api/v1/admin/users/{ref_user['id']}",
            headers=_auth_header(admin_token),
            json={"role": None},
        ).status_code
        == 422
    )

    # 4. Prevent Super Admin privilege escalation & Super Admin modification via liaison endpoints
    assert (
        api_client.patch(
            f"/api/v1/admin/users/{ref_user['id']}",
            headers=_auth_header(admin_token),
            json={"role": UserRole.SUPER_ADMIN.value},
        ).status_code
        == 422
    )
    assert (
        api_client.patch(
            f"/api/v1/admin/users/{admin_id}",
            headers=_auth_header(admin_token),
            json={"role": UserRole.REFERRING_LIAISON.value},
        ).status_code
        == 403
    )

    # 5. Account status deactivation/reactivation and status filter
    deact_resp = api_client.patch(
        f"/api/v1/admin/users/{ref_user['id']}/status",
        headers=_auth_header(admin_token),
        json={"is_active": False},
    )
    assert deact_resp.status_code == 200
    assert deact_resp.json()["is_active"] is False

    assert (
        api_client.post(
            "/api/v1/auth/login",
            json={"email": "abebe.tadesse@tash-health.org", "password": "LiaisonStrong!2026"},
        ).status_code
        == 403
    )

    inactive_users = api_client.get(
        "/api/v1/admin/users?is_active=false&liaisons_only=true",
        headers=_auth_header(admin_token),
    ).json()
    assert [u["id"] for u in inactive_users] == [ref_user["id"]]

    react_resp = api_client.patch(
        f"/api/v1/admin/users/{ref_user['id']}/status",
        headers=_auth_header(admin_token),
        json={"is_active": True},
    )
    assert react_resp.status_code == 200
    assert react_resp.json()["is_active"] is True

    # Self-deactivation blocked -> 400
    assert (
        api_client.patch(
            f"/api/v1/admin/users/{admin_id}/status",
            headers=_auth_header(admin_token),
            json={"is_active": False},
        ).status_code
        == 400
    )

    # Confirm profile & account audit events
    actions = set(db_session.scalars(select(AuditLog.action)).all())
    assert {"USER_CREATED", "USER_UPDATED", "USER_DEACTIVATED", "USER_ACTIVATED"}.issubset(
        actions
    )


def test_multi_hospital_assignments_primary_consistency_restrictions_and_audit_logs(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Verify multi-hospital assignments, primary consistency, inactive rules, history, and RBAC."""
    admin_token, _ = _bootstrap_admin_and_seed(api_client, db_session)

    hospitals = {
        h.code: h
        for h in db_session.scalars(select(Hospital).order_by(Hospital.code.asc())).all()
    }
    tash = hospitals["TASH"]
    uog = hospitals["UOG-CSH"]
    dm = hospitals["DM-CSH"]
    db_hosp = hospitals["DB-CSH"]

    # Departments across hospitals + one inactive department + one inactive hospital
    tash_active_dept = api_client.post(
        f"/api/v1/admin/hospitals/{tash.id}/departments",
        headers=_auth_header(admin_token),
        json={"name": "Cardiology", "code": "CARD"},
    ).json()
    tash_inactive_dept = api_client.post(
        f"/api/v1/admin/hospitals/{tash.id}/departments",
        headers=_auth_header(admin_token),
        json={"name": "Legacy Ward", "code": "OLD-WARD"},
    ).json()
    api_client.patch(
        f"/api/v1/admin/hospitals/{tash.id}/departments/{tash_inactive_dept['id']}/status",
        headers=_auth_header(admin_token),
        json={"is_active": False},
    )

    uog_dept = api_client.post(
        f"/api/v1/admin/hospitals/{uog.id}/departments",
        headers=_auth_header(admin_token),
        json={"name": "General Surgery", "code": "SURG"},
    ).json()

    api_client.patch(
        f"/api/v1/admin/hospitals/{db_hosp.id}/status",
        headers=_auth_header(admin_token),
        json={"is_active": False},
    )

    # Inactive hospital & inactive department cannot be used on user creation
    assert (
        api_client.post(
            "/api/v1/admin/users",
            headers=_auth_header(admin_token),
            json={
                "email": "blocked.hosp@referrix-health.org",
                "full_name": "Blocked Hospital Liaison",
                "password": "LiaisonStrong!2026",
                "role": UserRole.REFERRING_LIAISON.value,
                "primary_hospital_id": str(db_hosp.id),
            },
        ).status_code
        == 409
    )
    assert (
        api_client.post(
            "/api/v1/admin/users",
            headers=_auth_header(admin_token),
            json={
                "email": "blocked.dept@referrix-health.org",
                "full_name": "Blocked Dept Liaison",
                "password": "LiaisonStrong!2026",
                "role": UserRole.REFERRING_LIAISON.value,
                "primary_hospital_id": str(tash.id),
                "primary_department_id": tash_inactive_dept["id"],
            },
        ).status_code
        == 409
    )

    # Create liaison unassigned first, then build multi-hospital assignments
    user_resp = api_client.post(
        "/api/v1/admin/users",
        headers=_auth_header(admin_token),
        json={
            "email": "multi.liaison@referrix-health.org",
            "full_name": "Multi Hospital Liaison",
            "password": "LiaisonStrong!2026",
            "role": UserRole.REFERRING_LIAISON.value,
        },
    )
    assert user_resp.status_code == 201
    user_id = user_resp.json()["id"]

    # 1. Assign primary at TASH + active department, then secondary at UOG + active department
    a_tash = api_client.post(
        f"/api/v1/admin/users/{user_id}/assignments",
        headers=_auth_header(admin_token),
        json={
            "hospital_id": str(tash.id),
            "department_id": tash_active_dept["id"],
            "liaison_role": LiaisonRole.REFERRING.value,
            "is_primary": True,
        },
    ).json()
    assert a_tash["is_primary"] is True
    assert a_tash["department"]["id"] == tash_active_dept["id"]

    a_uog = api_client.post(
        f"/api/v1/admin/users/{user_id}/assignments",
        headers=_auth_header(admin_token),
        json={
            "hospital_id": str(uog.id),
            "department_id": uog_dept["id"],
            "liaison_role": LiaisonRole.REFERRING.value,
            "is_primary": False,
        },
    ).json()
    assert a_uog["is_primary"] is False

    # 2. Enforce department-hospital validation, inactive restrictions, and duplicate prevention
    assert (
        api_client.post(
            f"/api/v1/admin/users/{user_id}/assignments",
            headers=_auth_header(admin_token),
            json={
                "hospital_id": str(dm.id),
                "department_id": uog_dept["id"],  # Wrong hospital!
                "liaison_role": LiaisonRole.REFERRING.value,
                "is_primary": False,
            },
        ).status_code
        == 404
    )
    assert (
        api_client.post(
            f"/api/v1/admin/users/{user_id}/assignments",
            headers=_auth_header(admin_token),
            json={
                "hospital_id": str(tash.id),
                "department_id": tash_inactive_dept["id"],  # Inactive department!
                "liaison_role": LiaisonRole.RECEIVING.value,
                "is_primary": False,
            },
        ).status_code
        == 409
    )
    assert (
        api_client.post(
            f"/api/v1/admin/users/{user_id}/assignments",
            headers=_auth_header(admin_token),
            json={
                "hospital_id": str(db_hosp.id),  # Inactive hospital!
                "liaison_role": LiaisonRole.REFERRING.value,
                "is_primary": False,
            },
        ).status_code
        == 409
    )
    assert (
        api_client.post(
            f"/api/v1/admin/users/{user_id}/assignments",
            headers=_auth_header(admin_token),
            json={
                "hospital_id": str(tash.id),  # Duplicate active responsibility!
                "liaison_role": LiaisonRole.REFERRING.value,
                "is_primary": False,
            },
        ).status_code
        == 409
    )

    # 3. Promote UOG assignment to primary -> TASH assignment auto-demoted & primary_hospital_id synced
    promote_resp = api_client.patch(
        f"/api/v1/admin/assignments/{a_uog['id']}",
        headers=_auth_header(admin_token),
        json={"is_primary": True},
    )
    assert promote_resp.status_code == 200
    assert promote_resp.json()["is_primary"] is True

    profile_after_promote = api_client.get(
        f"/api/v1/admin/users/{user_id}",
        headers=_auth_header(admin_token),
    ).json()
    assert profile_after_promote["primary_hospital_id"] == str(uog.id)
    primary_flags = {
        a["id"]: a["is_primary"] for a in profile_after_promote["liaison_assignments"]
    }
    assert primary_flags == {a_uog["id"]: True, a_tash["id"]: False}

    # Change existing assignment: attempt cross-hospital dept mismatch -> 404; inactive dept -> 409; valid update -> 200
    assert (
        api_client.patch(
            f"/api/v1/admin/assignments/{a_tash['id']}",
            headers=_auth_header(admin_token),
            json={"department_id": uog_dept["id"]},
        ).status_code
        == 404
    )
    assert (
        api_client.patch(
            f"/api/v1/admin/assignments/{a_tash['id']}",
            headers=_auth_header(admin_token),
            json={"department_id": tash_inactive_dept["id"]},
        ).status_code
        == 409
    )
    assert (
        api_client.patch(
            f"/api/v1/admin/assignments/{a_tash['id']}",
            headers=_auth_header(admin_token),
            json={"is_active": False, "is_primary": True},
        ).status_code
        == 422
    )

    # Clear department on TASH assignment & switch liaison_role cleanly
    reassigned_tash = api_client.patch(
        f"/api/v1/admin/assignments/{a_tash['id']}",
        headers=_auth_header(admin_token),
        json={"department_id": None, "liaison_role": LiaisonRole.RECEIVING.value},
    )
    assert reassigned_tash.status_code == 200
    assert reassigned_tash.json()["department_id"] is None
    assert reassigned_tash.json()["liaison_role"] == LiaisonRole.RECEIVING.value

    # Switch primary hospital via PATCH /users/{id}/hospital back to TASH -> syncs is_primary cleanly
    switch_hosp = api_client.patch(
        f"/api/v1/admin/users/{user_id}/hospital",
        headers=_auth_header(admin_token),
        json={"hospital_id": str(tash.id)},
    )
    assert switch_hosp.status_code == 200
    assert switch_hosp.json()["primary_hospital_id"] == str(tash.id)
    switched_flags = {a["id"]: a["is_primary"] for a in switch_hosp.json()["liaison_assignments"]}
    assert switched_flags == {a_tash["id"]: True, a_uog["id"]: False}

    # 4. Deactivate primary TASH assignment -> historical record preserved, primary cleared consistently
    assert (
        api_client.delete(
            f"/api/v1/admin/assignments/{a_tash['id']}",
            headers=_auth_header(admin_token),
        ).status_code
        == 405
    )

    deact_assign = api_client.patch(
        f"/api/v1/admin/assignments/{a_tash['id']}/status",
        headers=_auth_header(admin_token),
        json={"is_active": False},
    )
    assert deact_assign.status_code == 200
    assert deact_assign.json()["is_active"] is False
    assert deact_assign.json()["is_primary"] is False

    profile_after_deact = api_client.get(
        f"/api/v1/admin/users/{user_id}",
        headers=_auth_header(admin_token),
    ).json()
    assert profile_after_deact["primary_hospital_id"] is None

    # Inactive assignment cannot be marked primary without activating it -> 422
    assert (
        api_client.patch(
            f"/api/v1/admin/assignments/{a_tash['id']}",
            headers=_auth_header(admin_token),
            json={"is_primary": True},
        ).status_code
        == 422
    )

    # Full assignment history retained; active-only & include_inactive hospital filter verified
    history = api_client.get(
        f"/api/v1/admin/users/{user_id}/assignments",
        headers=_auth_header(admin_token),
    ).json()
    assert len(history) == 2
    assert {a["id"]: a["is_active"] for a in history} == {a_uog["id"]: True, a_tash["id"]: False}

    active_at_tash_users = api_client.get(
        f"/api/v1/admin/users?hospital_id={tash.id}",
        headers=_auth_header(admin_token),
    ).json()
    assert active_at_tash_users == []

    hist_at_tash_users = api_client.get(
        f"/api/v1/admin/users?hospital_id={tash.id}&include_inactive_assignments=true",
        headers=_auth_header(admin_token),
    ).json()
    assert [u["id"] for u in hist_at_tash_users] == [user_id]

    # Deactivate UOG hospital while UOG assignment existed, then block reactivating assignment at inactive hospital
    api_client.patch(
        f"/api/v1/admin/hospitals/{uog.id}/status",
        headers=_auth_header(admin_token),
        json={"is_active": False},
    )
    api_client.patch(
        f"/api/v1/admin/assignments/{a_uog['id']}/status",
        headers=_auth_header(admin_token),
        json={"is_active": False},
    )
    assert (
        api_client.patch(
            f"/api/v1/admin/assignments/{a_uog['id']}/status",
            headers=_auth_header(admin_token),
            json={"is_active": True},
        ).status_code
        == 409
    )

    # Reactivating an assignment tied to a deactivated department is also blocked (409)
    api_client.patch(
        f"/api/v1/admin/assignments/{a_tash['id']}",
        headers=_auth_header(admin_token),
        json={"is_active": True, "department_id": tash_active_dept["id"]},
    )
    api_client.patch(
        f"/api/v1/admin/hospitals/{tash.id}/departments/{tash_active_dept['id']}/status",
        headers=_auth_header(admin_token),
        json={"is_active": False},
    )
    api_client.patch(
        f"/api/v1/admin/assignments/{a_tash['id']}/status",
        headers=_auth_header(admin_token),
        json={"is_active": False},
    )
    assert (
        api_client.patch(
            f"/api/v1/admin/assignments/{a_tash['id']}/status",
            headers=_auth_header(admin_token),
            json={"is_active": True},
        ).status_code
        == 409
    )
    api_client.patch(
        f"/api/v1/admin/hospitals/{tash.id}/departments/{tash_active_dept['id']}/status",
        headers=_auth_header(admin_token),
        json={"is_active": True},
    )

    # Reactivating TASH assignment succeeds once TASH & its department are active
    assert (
        api_client.patch(
            f"/api/v1/admin/assignments/{a_tash['id']}/status",
            headers=_auth_header(admin_token),
            json={"is_active": True},
        ).status_code
        == 200
    )

    # 5. Confirm all audit actions logged cleanly
    actions = set(db_session.scalars(select(AuditLog.action)).all())
    assert {
        "USER_CREATED",
        "USER_HOSPITAL_ASSIGNED",
        "LIAISON_ASSIGNMENT_CREATED",
        "LIAISON_ASSIGNMENT_UPDATED",
        "LIAISON_ASSIGNMENT_DEACTIVATED",
        "LIAISON_ASSIGNMENT_ACTIVATED",
    }.issubset(actions)

    # 6. Confirm Super Admin RBAC (401 unauthenticated, 403 for non-admin liaison)
    liaison_token = api_client.post(
        "/api/v1/auth/login",
        json={"email": "multi.liaison@referrix-health.org", "password": "LiaisonStrong!2026"},
    ).json()["access_token"]

    protected = [
        ("GET", f"/api/v1/admin/users/{user_id}", None),
        ("PATCH", f"/api/v1/admin/users/{user_id}", {"full_name": "Blocked Update"}),
        ("GET", f"/api/v1/admin/users/{user_id}/assignments", None),
        ("PATCH", f"/api/v1/admin/assignments/{a_tash['id']}", {"is_primary": True}),
    ]
    for method, url, body in protected:
        assert api_client.request(method, url, json=body).status_code == 401
        assert (
            api_client.request(
                method, url, json=body, headers=_auth_header(liaison_token)
            ).status_code
            == 403
        )

    assert (
        db_session.scalar(
            select(HospitalLiaisonAssignment.id).where(HospitalLiaisonAssignment.id == uuid.UUID(a_tash["id"]))
        )
        is not None
    )
