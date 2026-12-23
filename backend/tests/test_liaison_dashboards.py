"""Phase 5 backend tests for Referring and Receiving Liaison dashboards, RBAC, and hospital isolation."""

from datetime import datetime, timedelta, timezone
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
from app.models import (
    DestinationAttemptStatus,
    Hospital,
    LiaisonRole,
    Referral,
    ReferralDestinationAttempt,
    ReferralStatus,
    Specialty,
    UrgencyLevel,
    User,
    UserRole,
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


def _login(api_client: TestClient, email: str, password: str) -> str:
    resp = api_client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    return resp.json()["access_token"]


def _bootstrap_seed_and_admin(api_client: TestClient, db_session: Session) -> tuple[str, dict[str, Hospital]]:
    seed_hospitals(db_session)
    create_initial_super_admin(
        db_session,
        email="phase5.admin@referrix-health.org",
        full_name="Phase 5 Admin",
        password="AdminStrongPass!2026",
    )
    db_session.commit()
    token = _login(api_client, "phase5.admin@referrix-health.org", "AdminStrongPass!2026")
    hospitals = {
        h.code: h
        for h in db_session.scalars(select(Hospital).order_by(Hospital.code.asc())).all()
    }
    return token, hospitals


def test_liaison_dashboard_auth_role_assignment_and_inactive_restrictions(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Enforce 401, role RBAC, active assignment-role checks, and inactive hospital/assignment guards."""
    admin_token, hospitals = _bootstrap_seed_and_admin(api_client, db_session)
    tash = hospitals["TASH"]
    uog = hospitals["UOG-CSH"]

    # 1. Unauthenticated requests -> 401
    assert api_client.get("/api/v1/liaison/dashboard/referring").status_code == 401
    assert api_client.get("/api/v1/liaison/dashboard/receiving").status_code == 401

    # 2. Super Admin cannot hijack liaison dashboard endpoints -> 403
    assert (
        api_client.get(
            "/api/v1/liaison/dashboard/referring",
            headers=_auth_header(admin_token),
        ).status_code
        == 403
    )
    assert (
        api_client.get(
            "/api/v1/liaison/dashboard/receiving",
            headers=_auth_header(admin_token),
        ).status_code
        == 403
    )

    # 3. Referring Liaison created WITHOUT any active assignment -> 403
    unassigned_ref = api_client.post(
        "/api/v1/admin/users",
        headers=_auth_header(admin_token),
        json={
            "email": "unassigned.ref@tash-health.org",
            "full_name": "Unassigned Referring Liaison",
            "password": "LiaisonStrong!2026",
            "role": UserRole.REFERRING_LIAISON.value,
        },
    ).json()
    unassigned_token = _login(api_client, "unassigned.ref@tash-health.org", "LiaisonStrong!2026")
    assert (
        api_client.get(
            "/api/v1/liaison/dashboard/referring",
            headers=_auth_header(unassigned_token),
        ).status_code
        == 403
    )

    # Assign a RECEIVING responsibility at UOG to this liaison account:
    # under unified dual-capability, any active assignment at an active hospital grants both
    # Referring & Receiving dashboard access at UOG, while unassigned hospitals remain 403.
    uog_assign = api_client.post(
        f"/api/v1/admin/users/{unassigned_ref['id']}/assignments",
        headers=_auth_header(admin_token),
        json={
            "hospital_id": str(uog.id),
            "liaison_role": LiaisonRole.RECEIVING.value,
            "is_primary": False,
        },
    ).json()
    assert (
        api_client.get(
            "/api/v1/liaison/dashboard/referring",
            headers=_auth_header(unassigned_token),
        ).status_code
        == 200
    )
    assert (
        api_client.get(
            "/api/v1/liaison/dashboard/receiving",
            headers=_auth_header(unassigned_token),
        ).status_code
        == 200
    )

    # Now add an active primary assignment at TASH -> primary switches to TASH cleanly;
    # unassigned hospital DM still -> 403 (check via query param below)
    tash_ref_assign = api_client.post(
        f"/api/v1/admin/users/{unassigned_ref['id']}/assignments",
        headers=_auth_header(admin_token),
        json={
            "hospital_id": str(tash.id),
            "liaison_role": LiaisonRole.REFERRING.value,
            "is_primary": True,
        },
    ).json()

    empty_dash = api_client.get(
        "/api/v1/liaison/dashboard/referring",
        headers=_auth_header(unassigned_token),
    )
    assert empty_dash.status_code == 200
    payload = empty_dash.json()
    assert payload["selected_hospital"]["id"] == str(tash.id)
    assert {a["hospital_id"] for a in payload["active_assignments"]} == {str(tash.id), str(uog.id)}
    assert payload["referral_data_available"] is False
    assert payload["availability_notice"] is not None
    assert payload["stats"]["total_referrals"] == 0
    assert payload["status_distribution"] == []
    assert payload["recent_activity"] == []
    assert "hashed_password" not in json.dumps(payload)

    # Deactivate UOG assignment so UOG access is immediately revoked -> 403
    api_client.patch(
        f"/api/v1/admin/assignments/{uog_assign['id']}/status",
        headers=_auth_header(admin_token),
        json={"is_active": False},
    )
    assert (
        api_client.get(
            f"/api/v1/liaison/dashboard/referring?hospital_id={uog.id}",
            headers=_auth_header(unassigned_token),
        ).status_code
        == 403
    )

    # 4. Deactivate the assignment -> access immediately revoked (403)
    api_client.patch(
        f"/api/v1/admin/assignments/{tash_ref_assign['id']}/status",
        headers=_auth_header(admin_token),
        json={"is_active": False},
    )
    assert (
        api_client.get(
            "/api/v1/liaison/dashboard/referring",
            headers=_auth_header(unassigned_token),
        ).status_code
        == 403
    )

    # Reactivate assignment, then deactivate hospital -> access also revoked (403)
    api_client.patch(
        f"/api/v1/admin/assignments/{tash_ref_assign['id']}/status",
        headers=_auth_header(admin_token),
        json={"is_active": True},
    )
    api_client.patch(
        f"/api/v1/admin/hospitals/{tash.id}/status",
        headers=_auth_header(admin_token),
        json={"is_active": False},
    )
    assert (
        api_client.get(
            "/api/v1/liaison/dashboard/referring",
            headers=_auth_header(unassigned_token),
        ).status_code
        == 403
    )


def test_referring_and_receiving_dashboards_multi_hospital_isolation_and_metrics(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Verify exact DB aggregation, primary/selected hospital switching, activity limits, and isolation."""
    admin_token, hospitals = _bootstrap_seed_and_admin(api_client, db_session)
    tash = hospitals["TASH"]
    uog = hospitals["UOG-CSH"]
    fh = hospitals["FH-CSH"]
    dm = hospitals["DM-CSH"]

    # Create specialty for activity serialization check
    card_spec = Specialty(code="CARD", name="Cardiology", category="Medical", is_active=True)
    db_session.add(card_spec)
    db_session.flush()

    # Create Referring Liaison assigned to TASH (primary) and UOG (secondary)
    ref_user = api_client.post(
        "/api/v1/admin/users",
        headers=_auth_header(admin_token),
        json={
            "email": "ref.multi@tash-health.org",
            "full_name": "Multi-Hospital Referring Liaison",
            "password": "LiaisonStrong!2026",
            "role": UserRole.REFERRING_LIAISON.value,
            "primary_hospital_id": str(tash.id),
            "create_primary_assignment": True,
        },
    ).json()
    api_client.post(
        f"/api/v1/admin/users/{ref_user['id']}/assignments",
        headers=_auth_header(admin_token),
        json={
            "hospital_id": str(uog.id),
            "liaison_role": LiaisonRole.REFERRING.value,
            "is_primary": False,
        },
    )

    # Create Receiving Liaison assigned to FH-CSH (primary)
    api_client.post(
        "/api/v1/admin/users",
        headers=_auth_header(admin_token),
        json={
            "email": "rec.fh@felegehiwot-health.org",
            "full_name": "Felege Hiwot Receiving Liaison",
            "password": "LiaisonStrong!2026",
            "role": UserRole.RECEIVING_LIAISON.value,
            "primary_hospital_id": str(fh.id),
            "create_primary_assignment": True,
        },
    )

    ref_creator = db_session.get(User, uuid.UUID(ref_user["id"]))
    assert ref_creator is not None

    base_time = datetime(2026, 11, 12, 6, 0, tzinfo=timezone.utc)

    # Referrals initiated by TASH (6 referrals covering all status buckets)
    tash_referrals = [
        Referral(
            referral_code="REF-TASH-001",
            referring_hospital_id=tash.id,
            current_receiving_hospital_id=None,
            created_by_user_id=ref_creator.id,
            required_specialty_id=card_spec.id,
            status=ReferralStatus.REFERRAL_DRAFT,
            urgency_level=UrgencyLevel.ROUTINE,
            patient_synthetic_ref="SYN-001",
            clinical_summary="Synthetic placeholder draft.",
            created_at=base_time,
            updated_at=base_time,
        ),
        Referral(
            referral_code="REF-TASH-002",
            referring_hospital_id=tash.id,
            current_receiving_hospital_id=fh.id,
            created_by_user_id=ref_creator.id,
            required_specialty_id=card_spec.id,
            status=ReferralStatus.REFERRAL_SUBMITTED,
            urgency_level=UrgencyLevel.EMERGENCY,
            patient_synthetic_ref="SYN-002",
            clinical_summary="Submitted incoming referral to FH.",
            submitted_at=base_time + timedelta(minutes=10),
            created_at=base_time + timedelta(minutes=5),
            updated_at=base_time + timedelta(minutes=10),
        ),
        Referral(
            referral_code="REF-TASH-003",
            referring_hospital_id=tash.id,
            current_receiving_hospital_id=fh.id,
            created_by_user_id=ref_creator.id,
            required_specialty_id=card_spec.id,
            status=ReferralStatus.ACCEPTED,
            urgency_level=UrgencyLevel.URGENT,
            patient_synthetic_ref="SYN-003",
            clinical_summary="Accepted incoming referral at FH.",
            submitted_at=base_time + timedelta(minutes=20),
            created_at=base_time + timedelta(minutes=15),
            updated_at=base_time + timedelta(minutes=20),
        ),
        Referral(
            referral_code="REF-TASH-004",
            referring_hospital_id=tash.id,
            current_receiving_hospital_id=dm.id,
            created_by_user_id=ref_creator.id,
            status=ReferralStatus.REJECTED,
            urgency_level=UrgencyLevel.URGENT,
            patient_synthetic_ref="SYN-004",
            clinical_summary="Rejected at DM.",
            submitted_at=base_time + timedelta(minutes=30),
            created_at=base_time + timedelta(minutes=25),
            updated_at=base_time + timedelta(minutes=30),
        ),
        Referral(
            referral_code="REF-TASH-005",
            referring_hospital_id=tash.id,
            current_receiving_hospital_id=fh.id,
            created_by_user_id=ref_creator.id,
            status=ReferralStatus.COMPLETED,
            urgency_level=UrgencyLevel.ROUTINE,
            patient_synthetic_ref="SYN-005",
            clinical_summary="Completed referral at FH.",
            submitted_at=base_time + timedelta(minutes=40),
            completed_at=base_time + timedelta(minutes=50),
            created_at=base_time + timedelta(minutes=35),
            updated_at=base_time + timedelta(minutes=50),
        ),
        Referral(
            referral_code="REF-TASH-006",
            referring_hospital_id=tash.id,
            current_receiving_hospital_id=None,
            created_by_user_id=ref_creator.id,
            status=ReferralStatus.CANCELLED,
            urgency_level=UrgencyLevel.ROUTINE,
            patient_synthetic_ref="SYN-006",
            clinical_summary="Cancelled by referring.",
            created_at=base_time + timedelta(minutes=45),
            updated_at=base_time + timedelta(minutes=46),
        ),
    ]

    # Referral initiated by UOG (received by FH, rejected first by FH? We'll test rerouted attempt below!)
    uog_to_dm_rerouted = Referral(
        referral_code="REF-UOG-001",
        referring_hospital_id=uog.id,
        current_receiving_hospital_id=dm.id,
        created_by_user_id=ref_creator.id,
        status=ReferralStatus.ACCEPTED,
        urgency_level=UrgencyLevel.CRITICAL,
        patient_synthetic_ref="SYN-007",
        clinical_summary="Originally attempted FH then rerouted and accepted by DM.",
        submitted_at=base_time + timedelta(minutes=55),
        created_at=base_time + timedelta(minutes=52),
        updated_at=base_time + timedelta(minutes=55),
    )

    # Pre-submission draft initiated by UOG (must NOT leak to FH receiving dashboard!)
    uog_draft_not_submitted = Referral(
        referral_code="REF-UOG-DRAFT",
        referring_hospital_id=uog.id,
        current_receiving_hospital_id=fh.id,
        created_by_user_id=ref_creator.id,
        status=ReferralStatus.CONVERSATION_STARTED,
        urgency_level=UrgencyLevel.ROUTINE,
        patient_synthetic_ref="SYN-008",
        clinical_summary="Internal referring draft.",
        created_at=base_time + timedelta(minutes=58),
        updated_at=base_time + timedelta(minutes=58),
    )

    db_session.add_all([*tash_referrals, uog_to_dm_rerouted, uog_draft_not_submitted])
    db_session.flush()

    # Record historical rejected destination attempt at FH for REF-UOG-001 (now routed to DM)
    db_session.add(
        ReferralDestinationAttempt(
            referral_id=uog_to_dm_rerouted.id,
            receiving_hospital_id=fh.id,
            attempt_number=1,
            status=DestinationAttemptStatus.REJECTED,
            is_active_attempt=False,
        )
    )
    db_session.commit()

    ref_token = _login(api_client, "ref.multi@tash-health.org", "LiaisonStrong!2026")
    rec_token = _login(api_client, "rec.fh@felegehiwot-health.org", "LiaisonStrong!2026")

    # 1. Referring Dashboard default -> TASH (primary)
    ref_tash = api_client.get(
        "/api/v1/liaison/dashboard/referring?recent_limit=2",
        headers=_auth_header(ref_token),
    )
    assert ref_tash.status_code == 200
    tash_data = ref_tash.json()
    assert tash_data["selected_hospital"]["id"] == str(tash.id)
    assert len(tash_data["active_assignments"]) == 2
    assert tash_data["referral_data_available"] is True
    assert tash_data["stats"] == {
        "total_referrals": 6,
        "pending_referrals": 2,
        "accepted_referrals": 1,
        "rejected_referrals": 1,
        "completed_referrals": 1,
        "cancelled_referrals": 1,
    }
    # Recent limit enforced and does NOT leak UOG referrals or sensitive clinical prose
    assert len(tash_data["recent_activity"]) == 2
    assert all(item["referral_code"].startswith("REF-TASH-") for item in tash_data["recent_activity"])
    assert "clinical_summary" not in json.dumps(tash_data)

    # 2. Switch Referring Dashboard to secondary hospital UOG-CSH -> isolated UOG data
    ref_uog = api_client.get(
        f"/api/v1/liaison/dashboard/referring?hospital_id={uog.id}",
        headers=_auth_header(ref_token),
    )
    assert ref_uog.status_code == 200
    uog_data = ref_uog.json()
    assert uog_data["selected_hospital"]["id"] == str(uog.id)
    assert uog_data["stats"]["total_referrals"] == 2
    assert {item["referral_code"] for item in uog_data["recent_activity"]} == {
        "REF-UOG-001",
        "REF-UOG-DRAFT",
    }

    # Unassigned hospital DM or random UUID -> 403
    assert (
        api_client.get(
            f"/api/v1/liaison/dashboard/referring?hospital_id={dm.id}",
            headers=_auth_header(ref_token),
        ).status_code
        == 403
    )
    assert (
        api_client.get(
            f"/api/v1/liaison/dashboard/referring?hospital_id={uuid.uuid4()}",
            headers=_auth_header(ref_token),
        ).status_code
        == 403
    )

    # Dual-capability: ref_token can view Receiving Dashboard scoped to assigned TASH (200),
    # while unassigned hospital DM remains blocked (403)
    ref_rec_dash = api_client.get(
        "/api/v1/liaison/dashboard/receiving",
        headers=_auth_header(ref_token),
    )
    assert ref_rec_dash.status_code == 200
    assert ref_rec_dash.json()["selected_hospital"]["id"] == str(tash.id)
    assert (
        api_client.get(
            f"/api/v1/liaison/dashboard/receiving?hospital_id={dm.id}",
            headers=_auth_header(ref_token),
        ).status_code
        == 403
    )

    # 3. Receiving Dashboard for FH-CSH:
    # Sees REF-TASH-002 (SUBMITTED), REF-TASH-003 (ACCEPTED), REF-TASH-005 (COMPLETED),
    # plus historical rejected attempt REF-UOG-001; excludes pre-submission draft REF-UOG-DRAFT & DM-only REF-TASH-004!
    rec_fh = api_client.get(
        "/api/v1/liaison/dashboard/receiving",
        headers=_auth_header(rec_token),
    )
    assert rec_fh.status_code == 200
    fh_data = rec_fh.json()
    assert fh_data["selected_hospital"]["id"] == str(fh.id)
    assert fh_data["referral_data_available"] is True
    assert fh_data["stats"] == {
        "total_incoming_referrals": 4,
        "pending_incoming_referrals": 1,
        "accepted_referrals": 1,
        "rejected_referrals": 1,
        "completed_referrals": 1,
        "cancelled_referrals": 0,
    }
    fh_codes = {item["referral_code"] for item in fh_data["recent_activity"]}
    assert fh_codes == {"REF-TASH-002", "REF-TASH-003", "REF-TASH-005"}
    assert "REF-UOG-DRAFT" not in fh_codes
    assert "REF-TASH-004" not in fh_codes
    assert "clinical_summary" not in json.dumps(fh_data)

    # Dual-capability: FH liaison can view Referring Dashboard strictly for assigned FH-CSH (200),
    # while unassigned hospital TASH remains blocked (403) on both dashboards
    rec_ref_dash = api_client.get(
        "/api/v1/liaison/dashboard/referring",
        headers=_auth_header(rec_token),
    )
    assert rec_ref_dash.status_code == 200
    assert rec_ref_dash.json()["selected_hospital"]["id"] == str(fh.id)
    assert (
        api_client.get(
            f"/api/v1/liaison/dashboard/referring?hospital_id={tash.id}",
            headers=_auth_header(rec_token),
        ).status_code
        == 403
    )
    assert (
        api_client.get(
            f"/api/v1/liaison/dashboard/receiving?hospital_id={tash.id}",
            headers=_auth_header(rec_token),
        ).status_code
        == 403
    )
