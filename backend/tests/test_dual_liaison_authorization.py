"""Phase 1 backend security tests for dual-capability liaisons and self-approval guards."""

from datetime import datetime, timedelta, timezone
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
    Hospital,
    LiaisonRole,
    Specialty,
    UserRole,
)
from app.services.user_service import create_initial_super_admin

TEST_JWT_SECRET = "test-only-referrix-dual-liaison-jwt-secret-min-32"


@pytest.fixture()
def api_client(
    test_database_url: str,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> TestClient:
    """FastAPI TestClient backed by isolated test PostgreSQL DB and private storage."""
    dispose_engine()
    settings = Settings(
        _env_file=None,
        DATABASE_URL=test_database_url,
        TEST_DATABASE_URL=test_database_url,
        JWT_SECRET_KEY=TEST_JWT_SECRET,
        JWT_ALGORITHM="HS256",
        ACCESS_TOKEN_EXPIRE_MINUTES=30,
        STORAGE_ROOT=str(tmp_path / "dual_auth_storage"),
    )
    get_settings.cache_clear()
    for target in (
        "app.core.config.get_settings",
        "app.core.security.get_settings",
        "app.services.auth_service.get_settings",
        "app.db.session.get_settings",
        "app.api.v1.endpoints.auth.get_settings",
        "app.api.v1.endpoints.referral_documents.get_settings",
        "app.api.v1.endpoints.referrals.get_settings",
        "app.api.v1.endpoints.coordination.get_settings",
        "app.api.v1.endpoints.notifications.get_settings",
        "app.services.extraction_service.get_settings",
        "app.services.ai_conversation_service.get_settings",
    ):
        monkeypatch.setattr(target, lambda: settings)

    init_engine(settings)
    return TestClient(app)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _login(client: TestClient, email: str, password: str) -> str:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def _bootstrap_network(
    client: TestClient,
    db_session: Session,
) -> tuple[str, dict[str, Hospital], str]:
    seed_hospitals(db_session)
    create_initial_super_admin(
        db_session,
        email="superadmin.dual@referrix-health.org",
        full_name="Dual Test Super Admin",
        password="SuperAdminStrong!2026",
    )
    card_spec = Specialty(code="CARD", name="Cardiology", category="Medical", is_active=True)
    db_session.add(card_spec)
    db_session.commit()

    hospitals = {h.code: h for h in db_session.scalars(select(Hospital)).all()}
    admin_token = _login(client, "superadmin.dual@referrix-health.org", "SuperAdminStrong!2026")
    return admin_token, hospitals, str(card_spec.id)


def _create_liaison(
    client: TestClient,
    admin_token: str,
    *,
    email: str,
    full_name: str,
    role: UserRole,
    hospital_id: uuid.UUID,
) -> tuple[str, str]:
    created = client.post(
        "/api/v1/admin/users",
        headers=_auth(admin_token),
        json={
            "email": email,
            "full_name": full_name,
            "role": role.value,
            "password": "LiaisonPassword!2026",
            "primary_hospital_id": str(hospital_id),
            "create_primary_assignment": True,
        },
    )
    assert created.status_code == 201, created.text
    token = _login(client, email, "LiaisonPassword!2026")
    return created.json()["id"], token


def _create_and_submit_referral(
    client: TestClient,
    token: str,
    *,
    hospital_id: uuid.UUID | None,
    destination_hospital_id: uuid.UUID,
    specialty_id: str,
) -> tuple[str, str]:
    draft_payload = {
        "patient_full_name": "Synthetic Dual Patient",
        "patient_id": f"SYN-{uuid.uuid4().hex[:6]}",
        "age": "48 years",
        "sex": "FEMALE",
        "chief_complaint": "Persistent angina",
        "referral_reason": "Cardiology evaluation required",
        "requested_specialty": "Cardiology",
        "required_specialty_id": specialty_id,
        "urgency_level": "URGENT",
    }
    if hospital_id is not None:
        draft_payload["hospital_id"] = str(hospital_id)

    draft_res = client.post(
        "/api/v1/referrals/manual-drafts",
        headers=_auth(token),
        json=draft_payload,
    )
    assert draft_res.status_code == 201, draft_res.text
    draft_id = draft_res.json()["id"]

    submit_res = client.post(
        "/api/v1/referrals/submit",
        headers=_auth(token),
        json={
            "draft_id": draft_id,
            "destination_hospital_id": str(destination_hospital_id),
            "confirm_information": True,
        },
    )
    assert submit_res.status_code == 201, submit_res.text
    return draft_id, submit_res.json()["id"]


def test_all_liaisons_hold_both_capabilities_with_direction_and_hospital_isolation(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Both REFERRING_LIAISON and RECEIVING_LIAISON accounts can refer and receive within hospital scope."""
    admin_token, hospitals, spec_id = _bootstrap_network(api_client, db_session)
    uog = hospitals["UOG-CSH"]
    tash = hospitals["TASH"]
    fh = hospitals["FH-CSH"]

    # Account created with legacy RECEIVING_LIAISON role at UOG-CSH
    _, uog_liaison_token = _create_liaison(
        api_client,
        admin_token,
        email="uog.liaison@referrix-health.org",
        full_name="UOG Unified Liaison",
        role=UserRole.RECEIVING_LIAISON,
        hospital_id=uog.id,
    )
    # Colleague at UOG-CSH (must not edit/view UOG liaison's unsubmitted draft)
    _, uog_colleague_token = _create_liaison(
        api_client,
        admin_token,
        email="uog.colleague@referrix-health.org",
        full_name="UOG Colleague",
        role=UserRole.REFERRING_LIAISON,
        hospital_id=uog.id,
    )
    # Account created with legacy REFERRING_LIAISON role at TASH
    tash_user_id, tash_liaison_token = _create_liaison(
        api_client,
        admin_token,
        email="tash.liaison@referrix-health.org",
        full_name="TASH Unified Liaison",
        role=UserRole.REFERRING_LIAISON,
        hospital_id=tash.id,
    )
    # Unrelated third hospital liaison at FH-CSH
    _, fh_liaison_token = _create_liaison(
        api_client,
        admin_token,
        email="fh.liaison@referrix-health.org",
        full_name="FH Unrelated Liaison",
        role=UserRole.RECEIVING_LIAISON,
        hospital_id=fh.id,
    )

    # Give TASH liaison a second assignment row at TASH (RECEIVING alongside REFERRING):
    # verify dashboards/referrals deduplicate TASH cleanly into 1 assignment.
    second_row = api_client.post(
        f"/api/v1/admin/users/{tash_user_id}/assignments",
        headers=_auth(admin_token),
        json={
            "hospital_id": str(tash.id),
            "liaison_role": LiaisonRole.RECEIVING.value,
            "is_primary": False,
        },
    )
    assert second_row.status_code == 201
    tash_dash = api_client.get(
        "/api/v1/liaison/dashboard/receiving",
        headers=_auth(tash_liaison_token),
    )
    assert tash_dash.status_code == 200
    assert len(tash_dash.json()["active_assignments"]) == 1

    # 1. Legacy REFERRING_LIAISON at TASH can create/verify TASH hospital resources
    res_create = api_client.post(
        f"/api/v1/hospitals/{tash.id}/resources",
        headers=_auth(tash_liaison_token),
        json={
            "specialty_id": spec_id,
            "resource_type": "ICU_BED",
            "name": "Medical ICU",
            "total_capacity": 8,
            "available_capacity": 3,
            "availability_status": "AVAILABLE",
            "verify_now": True,
        },
    )
    assert res_create.status_code == 201

    # 2. Legacy RECEIVING_LIAISON at UOG-CSH can initiate matching, draft, PDF, and submit to TASH
    match_res = api_client.post(
        "/api/v1/matching/hospitals",
        headers=_auth(uog_liaison_token),
        json={"required_specialty_id": spec_id, "urgency_level": "URGENT"},
    )
    assert match_res.status_code == 200

    draft_id, ref_id = _create_and_submit_referral(
        api_client,
        uog_liaison_token,
        hospital_id=None,
        destination_hospital_id=tash.id,
        specialty_id=spec_id,
    )

    # Draft ownership preserved even within the same hospital
    assert (
        api_client.get(
            f"/api/v1/ai/referral-drafts/{draft_id}",
            headers=_auth(uog_colleague_token),
        ).status_code
        == 403
    )
    assert (
        api_client.patch(
            f"/api/v1/referrals/manual-drafts/{draft_id}",
            headers=_auth(uog_colleague_token),
            json={"chief_complaint": "Hijack attempt"},
        ).status_code
        == 403
    )

    # 3. Referral-direction isolation:
    # Referring-side UOG liaison CANNOT perform receiving actions on outgoing referral
    assert (
        api_client.post(
            f"/api/v1/referrals/{ref_id}/mark-under-review",
            headers=_auth(uog_liaison_token),
        ).status_code
        == 403
    )
    assert (
        api_client.post(
            f"/api/v1/referrals/{ref_id}/decision",
            headers=_auth(uog_liaison_token),
            json={"decision": "ACCEPTED"},
        ).status_code
        == 403
    )

    # Receiving-side TASH liaison sees incoming referral via explicit scope=RECEIVING
    # and empty outgoing list via scope=REFERRING; UOG liaison sees outgoing via scope=REFERRING.
    tash_incoming = api_client.get(
        "/api/v1/referrals?scope=RECEIVING",
        headers=_auth(tash_liaison_token),
    )
    assert tash_incoming.status_code == 200
    assert tash_incoming.json()["role_scope"] == "RECEIVING"
    assert [item["id"] for item in tash_incoming.json()["items"]] == [ref_id]

    tash_outgoing = api_client.get(
        "/api/v1/referrals?scope=REFERRING",
        headers=_auth(tash_liaison_token),
    )
    assert tash_outgoing.status_code == 200
    assert tash_outgoing.json()["role_scope"] == "REFERRING"
    assert tash_outgoing.json()["items"] == []

    uog_outgoing = api_client.get(
        "/api/v1/referrals?scope=REFERRING",
        headers=_auth(uog_liaison_token),
    )
    assert uog_outgoing.status_code == 200
    assert uog_outgoing.json()["role_scope"] == "REFERRING"
    assert [item["id"] for item in uog_outgoing.json()["items"]] == [ref_id]

    uog_incoming = api_client.get(
        "/api/v1/referrals?scope=RECEIVING",
        headers=_auth(uog_liaison_token),
    )
    assert uog_incoming.status_code == 200
    assert uog_incoming.json()["role_scope"] == "RECEIVING"
    assert uog_incoming.json()["items"] == []

    assert (
        api_client.post(
            f"/api/v1/referrals/{ref_id}/cancel",
            headers=_auth(tash_liaison_token),
            json={"reason": "Receiving side cannot cancel as referring"},
        ).status_code
        == 403
    )
    assert (
        api_client.get(
            f"/api/v1/referrals/{ref_id}/alternative-candidates",
            headers=_auth(tash_liaison_token),
        ).status_code
        == 403
    )

    # Unrelated 3rd hospital FH-CSH liaison has zero access
    assert (
        api_client.get(f"/api/v1/referrals/{ref_id}", headers=_auth(fh_liaison_token)).status_code
        == 403
    )
    assert (
        api_client.post(
            f"/api/v1/referrals/{ref_id}/decision",
            headers=_auth(fh_liaison_token),
            json={"decision": "ACCEPTED"},
        ).status_code
        == 403
    )

    # Super Admin stays separated from clinical referral endpoints
    for admin_blocked_url in (
        f"/api/v1/referrals/{ref_id}",
        "/api/v1/referrals",
        "/api/v1/liaison/dashboard/referring",
        "/api/v1/liaison/dashboard/receiving",
        "/api/v1/ai/conversations",
        "/api/v1/ai/referral-drafts",
    ):
        assert api_client.get(admin_blocked_url, headers=_auth(admin_token)).status_code == 403
    assert api_client.get("/api/v1/admin/overview", headers=_auth(admin_token)).status_code == 200

    # Normal processing by TASH liaison succeeds cleanly
    accept_res = api_client.post(
        f"/api/v1/referrals/{ref_id}/decision",
        headers=_auth(tash_liaison_token),
        json={"decision": "ACCEPTED", "reason": "Bed confirmed"},
    )
    assert accept_res.status_code == 200, accept_res.text
    assert accept_res.json()["status"] == "ACCEPTED"

    appt_start = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()
    appt_res = api_client.post(
        f"/api/v1/referrals/{ref_id}/appointments",
        headers=_auth(tash_liaison_token),
        json={"scheduled_start": appt_start, "confirm_immediately": True},
    )
    assert appt_res.status_code == 201

    # Coordinate transfer as referring-side UOG liaison; receiving-only actions remain blocked on UOG
    tr_res = api_client.post(
        f"/api/v1/referrals/{ref_id}/transfers",
        headers=_auth(uog_liaison_token),
        json={"transport_mode": "ALS Ambulance"},
    )
    assert tr_res.status_code == 201
    tr_id = tr_res.json()["id"]
    assert (
        api_client.patch(
            f"/api/v1/referrals/{ref_id}/transfers/{tr_id}",
            headers=_auth(uog_liaison_token),
            json={"status": "ARRIVED"},
        ).status_code
        == 403
    )

    assert (
        api_client.patch(
            f"/api/v1/referrals/{ref_id}/transfers/{tr_id}",
            headers=_auth(uog_liaison_token),
            json={"status": "DISPATCHED"},
        ).status_code
        == 200
    )
    arrived_res = api_client.patch(
        f"/api/v1/referrals/{ref_id}/transfers/{tr_id}",
        headers=_auth(tash_liaison_token),
        json={"status": "ARRIVED"},
    )
    assert arrived_res.status_code == 200

    # At HANDOVER stage, receiving liaison MUST retain 'update_transfer' in allowed_next_actions
    handover_detail = api_client.get(
        f"/api/v1/referrals/{ref_id}",
        headers=_auth(tash_liaison_token),
    )
    assert handover_detail.status_code == 200
    assert handover_detail.json()["status"] == "HANDOVER"
    assert "update_transfer" in handover_detail.json()["allowed_next_actions"]

    done_res = api_client.patch(
        f"/api/v1/referrals/{ref_id}/transfers/{tr_id}",
        headers=_auth(tash_liaison_token),
        json={"status": "HANDOVER_COMPLETE"},
    )
    assert done_res.status_code == 200
    assert done_res.json()["status"] == "HANDOVER_COMPLETE"


def test_self_approval_and_receiving_actions_blocked_for_referral_creator(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """A referral creator assigned to both hospitals cannot perform any receiving-side action on it."""
    admin_token, hospitals, spec_id = _bootstrap_network(api_client, db_session)
    uog = hospitals["UOG-CSH"]
    tash = hospitals["TASH"]

    # Liaison with active assignments at BOTH UOG-CSH (primary) and TASH (secondary)
    dual_user_id, dual_token = _create_liaison(
        api_client,
        admin_token,
        email="multi.liaison@referrix-health.org",
        full_name="Multi-Hospital Liaison",
        role=UserRole.REFERRING_LIAISON,
        hospital_id=uog.id,
    )
    add_tash = api_client.post(
        f"/api/v1/admin/users/{dual_user_id}/assignments",
        headers=_auth(admin_token),
        json={
            "hospital_id": str(tash.id),
            "liaison_role": LiaisonRole.RECEIVING.value,
            "is_primary": False,
        },
    )
    assert add_tash.status_code == 201
    tash_assign_id = add_tash.json()["id"]

    # Another authorized liaison at TASH (who did NOT create the referral)
    _, other_tash_token = _create_liaison(
        api_client,
        admin_token,
        email="tash.reviewer@referrix-health.org",
        full_name="Independent TASH Reviewer",
        role=UserRole.RECEIVING_LIAISON,
        hospital_id=tash.id,
    )

    _, ref_id = _create_and_submit_referral(
        api_client,
        dual_token,
        hospital_id=uog.id,
        destination_hospital_id=tash.id,
        specialty_id=spec_id,
    )

    # Creator sees detail and referring actions, but ALL receiving actions MUST be excluded
    detail_self = api_client.get(f"/api/v1/referrals/{ref_id}", headers=_auth(dual_token))
    assert detail_self.status_code == 200
    self_actions = set(detail_self.json()["allowed_next_actions"])
    assert "reroute" in self_actions
    assert "cancel" in self_actions
    for blocked_action in ("mark_under_review", "accept", "reject", "request_info", "manage_appointments"):
        assert blocked_action not in self_actions

    # 1. Creator blocked from mark-under-review (403)
    self_review = api_client.post(
        f"/api/v1/referrals/{ref_id}/mark-under-review",
        headers=_auth(dual_token),
    )
    assert self_review.status_code == 403
    assert "created" in self_review.json()["detail"].lower()

    # 2. Creator blocked from accept, reject, and request_info decisions (403)
    for decision_payload in (
        {"decision": "ACCEPTED", "reason": "Self-approval attempt"},
        {"decision": "REJECTED", "reason": "Self-rejection attempt"},
        {"decision": "ADDITIONAL_INFO_REQUESTED", "reason": "Self info-request attempt"},
    ):
        self_dec = api_client.post(
            f"/api/v1/referrals/{ref_id}/decision",
            headers=_auth(dual_token),
            json=decision_payload,
        )
        assert self_dec.status_code == 403, f"Expected 403 for {decision_payload}"
        assert "created" in self_dec.json()["detail"].lower()

    # Independent TASH liaison marks under review and requests additional info
    detail_other = api_client.get(f"/api/v1/referrals/{ref_id}", headers=_auth(other_tash_token))
    assert detail_other.status_code == 200
    assert {"mark_under_review", "accept", "reject", "request_info"} <= set(
        detail_other.json()["allowed_next_actions"]
    )
    assert (
        api_client.post(
            f"/api/v1/referrals/{ref_id}/mark-under-review",
            headers=_auth(other_tash_token),
        ).status_code
        == 200
    )
    assert (
        api_client.post(
            f"/api/v1/referrals/{ref_id}/decision",
            headers=_auth(other_tash_token),
            json={"decision": "ADDITIONAL_INFO_REQUESTED", "reason": "Provide latest ECG"},
        ).status_code
        == 200
    )

    # Creator CAN STILL perform legitimate referring-side actions (provide-info + alternative candidates)
    assert (
        api_client.get(
            f"/api/v1/referrals/{ref_id}/alternative-candidates",
            headers=_auth(dual_token),
        ).status_code
        == 200
    )
    assert (
        api_client.post(
            f"/api/v1/referrals/{ref_id}/provide-info",
            headers=_auth(dual_token),
            json={"response_note": "ST-elevation noted on repeat ECG"},
        ).status_code
        == 200
    )

    # Independent TASH liaison accepts referral
    other_accept = api_client.post(
        f"/api/v1/referrals/{ref_id}/decision",
        headers=_auth(other_tash_token),
        json={"decision": "ACCEPTED", "reason": "Approved by independent reviewer"},
    )
    assert other_accept.status_code == 200
    assert other_accept.json()["status"] == "ACCEPTED"

    # 3. Creator blocked from creating receiving-side appointments (403)
    appt_start = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()
    self_create_appt = api_client.post(
        f"/api/v1/referrals/{ref_id}/appointments",
        headers=_auth(dual_token),
        json={"scheduled_start": appt_start, "confirm_immediately": False},
    )
    assert self_create_appt.status_code == 403
    assert "created" in self_create_appt.json()["detail"].lower()

    # Independent TASH liaison creates appointment; creator blocked from updating it (403)
    other_create_appt = api_client.post(
        f"/api/v1/referrals/{ref_id}/appointments",
        headers=_auth(other_tash_token),
        json={"scheduled_start": appt_start, "confirm_immediately": False},
    )
    assert other_create_appt.status_code == 201
    appt_id = other_create_appt.json()["id"]

    self_update_appt = api_client.patch(
        f"/api/v1/referrals/{ref_id}/appointments/{appt_id}",
        headers=_auth(dual_token),
        json={"status": "CONFIRMED"},
    )
    assert self_update_appt.status_code == 403
    assert "created" in self_update_appt.json()["detail"].lower()

    # Creator's allowed_next_actions at ACCEPTED excludes manage_appointments, keeps referring transfer actions
    accepted_self = api_client.get(f"/api/v1/referrals/{ref_id}", headers=_auth(dual_token))
    assert "manage_appointments" not in accepted_self.json()["allowed_next_actions"]
    assert "coordinate_transfer" in accepted_self.json()["allowed_next_actions"]

    assert (
        api_client.patch(
            f"/api/v1/referrals/{ref_id}/appointments/{appt_id}",
            headers=_auth(other_tash_token),
            json={"status": "CONFIRMED"},
        ).status_code
        == 200
    )

    # Creator CAN STILL perform referring-side transfer creation, DISPATCHED, and IN_TRANSIT
    tr_res = api_client.post(
        f"/api/v1/referrals/{ref_id}/transfers",
        headers=_auth(dual_token),
        json={"transport_mode": "ALS Ambulance"},
    )
    assert tr_res.status_code == 201
    tr_id = tr_res.json()["id"]
    assert (
        api_client.patch(
            f"/api/v1/referrals/{ref_id}/transfers/{tr_id}",
            headers=_auth(dual_token),
            json={"status": "DISPATCHED"},
        ).status_code
        == 200
    )
    assert (
        api_client.patch(
            f"/api/v1/referrals/{ref_id}/transfers/{tr_id}",
            headers=_auth(dual_token),
            json={"status": "IN_TRANSIT"},
        ).status_code
        == 200
    )

    # 4. Creator blocked from confirming arrival (ARRIVED) and completing handover (HANDOVER_COMPLETE)
    self_arrived = api_client.patch(
        f"/api/v1/referrals/{ref_id}/transfers/{tr_id}",
        headers=_auth(dual_token),
        json={"status": "ARRIVED"},
    )
    assert self_arrived.status_code == 403
    assert "created" in self_arrived.json()["detail"].lower()

    self_handover = api_client.patch(
        f"/api/v1/referrals/{ref_id}/transfers/{tr_id}",
        headers=_auth(dual_token),
        json={"status": "HANDOVER_COMPLETE"},
    )
    assert self_handover.status_code == 403
    assert "created" in self_handover.json()["detail"].lower()

    # Independent TASH liaison confirms arrival -> at HANDOVER, creator loses update_transfer completely
    assert (
        api_client.patch(
            f"/api/v1/referrals/{ref_id}/transfers/{tr_id}",
            headers=_auth(other_tash_token),
            json={"status": "ARRIVED"},
        ).status_code
        == 200
    )
    handover_self = api_client.get(f"/api/v1/referrals/{ref_id}", headers=_auth(dual_token))
    assert handover_self.status_code == 200
    assert handover_self.json()["status"] == "HANDOVER"
    assert "update_transfer" not in handover_self.json()["allowed_next_actions"]
    assert "manage_appointments" not in handover_self.json()["allowed_next_actions"]
    assert "cancel" in handover_self.json()["allowed_next_actions"]

    assert (
        api_client.patch(
            f"/api/v1/referrals/{ref_id}/transfers/{tr_id}",
            headers=_auth(dual_token),
            json={"status": "HANDOVER_COMPLETE"},
        ).status_code
        == 403
    )

    # Independent TASH liaison completes handover cleanly
    done_res = api_client.patch(
        f"/api/v1/referrals/{ref_id}/transfers/{tr_id}",
        headers=_auth(other_tash_token),
        json={"status": "HANDOVER_COMPLETE"},
    )
    assert done_res.status_code == 200
    assert done_res.json()["status"] == "HANDOVER_COMPLETE"

    # Creator can still cancel another referral they created (legitimate referring-side action)
    _, cancel_ref_id = _create_and_submit_referral(
        api_client,
        dual_token,
        hospital_id=uog.id,
        destination_hospital_id=tash.id,
        specialty_id=spec_id,
    )
    assert (
        api_client.post(
            f"/api/v1/referrals/{cancel_ref_id}/cancel",
            headers=_auth(dual_token),
            json={"reason": "Patient stabilized locally"},
        ).status_code
        == 200
    )

    # Deactivating dual_user's TASH assignment revokes TASH incoming dashboard immediately
    deact = api_client.patch(
        f"/api/v1/admin/assignments/{tash_assign_id}/status",
        headers=_auth(admin_token),
        json={"is_active": False},
    )
    assert deact.status_code == 200
    assert (
        api_client.get(
            f"/api/v1/liaison/dashboard/receiving?hospital_id={tash.id}",
            headers=_auth(dual_token),
        ).status_code
        == 403
    )


def test_creator_cannot_use_receiving_side_to_manage_transfer_after_referring_assignment_revoked(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """If a creator loses their referring assignment but keeps receiving, transfer mutations stay blocked."""
    admin_token, hospitals, spec_id = _bootstrap_network(api_client, db_session)
    uog = hospitals["UOG-CSH"]
    tash = hospitals["TASH"]

    dual_user_id, dual_token = _create_liaison(
        api_client,
        admin_token,
        email="revoked.ref@referrix-health.org",
        full_name="Creator Losing Referring Scope",
        role=UserRole.REFERRING_LIAISON,
        hospital_id=uog.id,
    )
    uog_assign_id = api_client.get(
        f"/api/v1/admin/users/{dual_user_id}/assignments",
        headers=_auth(admin_token),
    ).json()[0]["id"]
    api_client.post(
        f"/api/v1/admin/users/{dual_user_id}/assignments",
        headers=_auth(admin_token),
        json={
            "hospital_id": str(tash.id),
            "liaison_role": LiaisonRole.RECEIVING.value,
            "is_primary": False,
        },
    )
    _, other_tash_token = _create_liaison(
        api_client,
        admin_token,
        email="independent.tash@referrix-health.org",
        full_name="Independent TASH Approver",
        role=UserRole.RECEIVING_LIAISON,
        hospital_id=tash.id,
    )
    _, ref_id = _create_and_submit_referral(
        api_client,
        dual_token,
        hospital_id=uog.id,
        destination_hospital_id=tash.id,
        specialty_id=spec_id,
    )
    assert (
        api_client.post(
            f"/api/v1/referrals/{ref_id}/decision",
            headers=_auth(other_tash_token),
            json={"decision": "ACCEPTED", "reason": "Accepted"},
        ).status_code
        == 200
    )

    # Revoke creator's UOG (referring) assignment while TASH (receiving) remains active
    assert (
        api_client.patch(
            f"/api/v1/admin/assignments/{uog_assign_id}/status",
            headers=_auth(admin_token),
            json={"is_active": False},
        ).status_code
        == 200
    )

    detail = api_client.get(f"/api/v1/referrals/{ref_id}", headers=_auth(dual_token))
    assert detail.status_code == 200
    assert detail.json()["allowed_next_actions"] == []

    # Creator cannot create or mutate transfers via remaining receiving-side assignment
    assert (
        api_client.post(
            f"/api/v1/referrals/{ref_id}/transfers",
            headers=_auth(dual_token),
            json={"transport_mode": "ALS Ambulance"},
        ).status_code
        == 403
    )
    tr_id = api_client.post(
        f"/api/v1/referrals/{ref_id}/transfers",
        headers=_auth(other_tash_token),
        json={"transport_mode": "ALS Ambulance"},
    ).json()["id"]
    assert (
        api_client.patch(
            f"/api/v1/referrals/{ref_id}/transfers/{tr_id}",
            headers=_auth(dual_token),
            json={"status": "DISPATCHED"},
        ).status_code
        == 403
    )


def test_primary_hospital_id_without_active_assignment_grants_no_liaison_access(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Active assignments are the single source of truth; primary_hospital_id alone grants nothing."""
    from app.models import User

    admin_token, hospitals, _ = _bootstrap_network(api_client, db_session)
    uog = hospitals["UOG-CSH"]

    # Create liaison with primary_hospital_id set and NO assignment row
    create_res = api_client.post(
        "/api/v1/admin/users",
        headers=_auth(admin_token),
        json={
            "email": "no.assignment@referrix-health.org",
            "full_name": "Primary Only Liaison",
            "role": UserRole.REFERRING_LIAISON.value,
            "password": "LiaisonPassword!2026",
            "primary_hospital_id": str(uog.id),
            "create_primary_assignment": False,
        },
    )
    assert create_res.status_code == 201, create_res.text
    user_id = uuid.UUID(create_res.json()["id"])
    assert create_res.json()["primary_hospital_id"] == str(uog.id)
    assert create_res.json()["liaison_assignments"] == []

    no_assign_token = _login(api_client, "no.assignment@referrix-health.org", "LiaisonPassword!2026")

    # 1. Zero access via primary_hospital_id alone
    assert api_client.get("/api/v1/hospitals", headers=_auth(no_assign_token)).json() == []
    assert (
        api_client.get(f"/api/v1/hospitals/{uog.id}", headers=_auth(no_assign_token)).status_code
        == 403
    )
    assert (
        api_client.get(
            f"/api/v1/hospitals/{uog.id}/departments",
            headers=_auth(no_assign_token),
        ).status_code
        == 403
    )
    assert (
        api_client.get(
            "/api/v1/liaison/dashboard/referring",
            headers=_auth(no_assign_token),
        ).status_code
        == 403
    )
    assert (
        api_client.get(
            "/api/v1/liaison/dashboard/receiving",
            headers=_auth(no_assign_token),
        ).status_code
        == 403
    )
    assert (
        api_client.get("/api/v1/referrals", headers=_auth(no_assign_token)).status_code == 403
    )

    # 2. SUPER_ADMIN remains completely unaffected and sees all hospitals
    admin_hospitals = api_client.get("/api/v1/hospitals", headers=_auth(admin_token))
    assert admin_hospitals.status_code == 200
    assert len(admin_hospitals.json()) == len(hospitals)
    assert (
        api_client.get(f"/api/v1/hospitals/{uog.id}", headers=_auth(admin_token)).status_code
        == 200
    )
    assert (
        api_client.get(
            f"/api/v1/hospitals/{uog.id}/departments",
            headers=_auth(admin_token),
        ).status_code
        == 200
    )

    # 3. Granting an active assignment unlocks access immediately
    assign_res = api_client.post(
        f"/api/v1/admin/users/{user_id}/assignments",
        headers=_auth(admin_token),
        json={
            "hospital_id": str(uog.id),
            "liaison_role": LiaisonRole.REFERRING.value,
            "is_primary": True,
        },
    )
    assert assign_res.status_code == 201
    assign_id = assign_res.json()["id"]
    assert [h["id"] for h in api_client.get("/api/v1/hospitals", headers=_auth(no_assign_token)).json()] == [
        str(uog.id)
    ]
    assert (
        api_client.get(f"/api/v1/hospitals/{uog.id}", headers=_auth(no_assign_token)).status_code
        == 200
    )

    # 4. Revoking the assignment immediately revokes access even if primary_hospital_id stays populated
    assert (
        api_client.patch(
            f"/api/v1/admin/assignments/{assign_id}/status",
            headers=_auth(admin_token),
            json={"is_active": False},
        ).status_code
        == 200
    )
    db_user = db_session.get(User, user_id)
    assert db_user is not None
    db_user.primary_hospital_id = uog.id
    db_session.commit()

    assert api_client.get("/api/v1/hospitals", headers=_auth(no_assign_token)).json() == []
    assert (
        api_client.get(f"/api/v1/hospitals/{uog.id}", headers=_auth(no_assign_token)).status_code
        == 403
    )
    assert (
        api_client.get(
            f"/api/v1/hospitals/{uog.id}/departments",
            headers=_auth(no_assign_token),
        ).status_code
        == 403
    )
    assert (
        api_client.get(
            "/api/v1/liaison/dashboard/referring",
            headers=_auth(no_assign_token),
        ).status_code
        == 403
    )
