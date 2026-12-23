"""Phase 4 Checkpoint 2 tests: Read-only PostgreSQL AI retrieval tools & authorization isolation."""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
import json
import logging
import uuid

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.seed import seed_hospitals
from app.db.session import dispose_engine, init_engine
from app.main import app
from app.models import (
    Appointment,
    AppointmentStatus,
    AuditLog,
    Conversation,
    DraftExtractionStatus,
    Hospital,
    HospitalDepartment,
    HospitalLiaisonAssignment,
    HospitalResource,
    LiaisonRole,
    Notification,
    Referral,
    ReferralDecision,
    ReferralDraft,
    ReferralResponse,
    ReferralStatus,
    ResourceAvailabilityStatus,
    ResourceType,
    Specialty,
    UrgencyLevel,
    User,
    UserRole,
    VerificationStatus,
)
from app.services.ai import (
    AIProviderResponseError,
    AIToolCall,
    AIToolExecutionContext,
    AIToolExecutionError,
    AIToolNotAllowedError,
    AIToolValidationError,
    build_database_tool_registry,
)
from app.services.user_service import create_initial_super_admin

TEST_JWT_SECRET = "test-only-referrix-cp2-db-tools-secret-32chars"
FAKE_GEMINI_SECRET = "AIzaMockCheckpoint2DbToolsSecretNeverLeak12"


@pytest.fixture()
def api_client(
    test_database_url: str,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    """Isolated FastAPI TestClient wired to test PostgreSQL with Gemini active."""
    del db_session
    dispose_engine()
    test_settings = Settings(
        _env_file=None,
        DATABASE_URL=test_database_url,
        TEST_DATABASE_URL=test_database_url,
        JWT_SECRET_KEY=TEST_JWT_SECRET,
        JWT_ALGORITHM="HS256",
        ACCESS_TOKEN_EXPIRE_MINUTES=30,
        AI_PROVIDER="gemini",
        AI_EXTRACTION_PROVIDER="gemini",
        GEMINI_API_KEY=FAKE_GEMINI_SECRET,
        GEMINI_MODEL="gemini-3.5-flash-lite",
    )
    get_settings.cache_clear()
    monkeypatch.setattr("app.core.config.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.core.security.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.services.auth_service.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.db.session.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.api.v1.endpoints.ai_conversations.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.services.ai_conversation_service.get_settings", lambda: test_settings)
    init_engine(test_settings)
    try:
        yield TestClient(app)
    finally:
        dispose_engine()
        get_settings.cache_clear()


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _login(api_client: TestClient, email: str, password: str) -> str:
    resp = api_client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _ctx_for(
    db: Session,
    *,
    user: User,
    hospital_id: uuid.UUID,
    authorized_hospital_ids: frozenset[uuid.UUID] | None = None,
) -> AIToolExecutionContext:
    return AIToolExecutionContext(
        user_id=user.id,
        hospital_id=hospital_id,
        authorized_hospital_ids=authorized_hospital_ids or frozenset({hospital_id}),
        db=db,
        user=user,
        secrets_to_redact=(FAKE_GEMINI_SECRET, TEST_JWT_SECRET),
    )


def _seed_clinical_scenario(db: Session, api_client: TestClient) -> dict:
    """Create hospitals, specialties, departments, resources, users, drafts, referrals, and notifications."""
    seed_hospitals(db)
    admin = create_initial_super_admin(
        db,
        email="cp2.admin@referrix-health.org",
        full_name="CP2 Super Admin",
        password="AdminStrongPass!2026",
    )
    db.commit()
    admin_token = _login(api_client, "cp2.admin@referrix-health.org", "AdminStrongPass!2026")

    hospitals = {
        h.code: h
        for h in db.scalars(select(Hospital)).all()
    }
    uog = hospitals["UOG-CSH"]
    tash = hospitals["TASH"]
    fh = hospitals["FH-CSH"]
    db_csh = hospitals["DB-CSH"]

    # Create one inactive hospital to verify inactive hospital exclusion.
    inactive_hosp = Hospital(
        code="INACT-HOSP",
        name="Deactivated Regional Clinic",
        city="Bahir Dar",
        region="Amhara",
        is_active=False,
    )
    db.add(inactive_hosp)

    cardio = Specialty(code="CARDIO", name="Cardiology", category="Medical", is_active=True)
    neuro = Specialty(code="NEURO", name="Neurology", category="Medical", is_active=True)
    inactive_spec = Specialty(code="OLD-SPEC", name="Retired Specialty", category="Other", is_active=False)
    db.add_all([cardio, neuro, inactive_spec])
    db.flush()

    tash_cardio_dept = HospitalDepartment(
        hospital_id=tash.id,
        specialty_id=cardio.id,
        name="Adult Cardiology Unit",
        code="TASH-CARD",
        is_active=True,
    )
    uog_med_dept = HospitalDepartment(
        hospital_id=uog.id,
        specialty_id=neuro.id,
        name="Neurology Department",
        code="UOG-NEURO",
        is_active=True,
    )
    inactive_hosp_dept = HospitalDepartment(
        hospital_id=inactive_hosp.id,
        specialty_id=cardio.id,
        name="Inactive Clinic Cardiology",
        code="INACT-CARD",
        is_active=True,
    )
    db.add_all([tash_cardio_dept, uog_med_dept, inactive_hosp_dept])
    db.flush()

    now = datetime.now(timezone.utc)
    res_verified = HospitalResource(
        hospital_id=tash.id,
        department_id=tash_cardio_dept.id,
        specialty_id=cardio.id,
        resource_type=ResourceType.ICU_BED,
        name="Cardiac ICU Beds",
        code="TASH-CICU",
        total_capacity=10,
        available_capacity=3,
        unit="beds",
        availability_status=ResourceAvailabilityStatus.LIMITED,
        verification_status=VerificationStatus.VERIFIED,
        is_demo_data=False,
        verified_by_user_id=admin.id,
        verified_at=now - timedelta(hours=2),
        verification_notes="Confirmed with shift lead.",
        is_active=True,
    )
    res_stale = HospitalResource(
        hospital_id=tash.id,
        department_id=tash_cardio_dept.id,
        specialty_id=cardio.id,
        resource_type=ResourceType.DIAGNOSTIC,
        name="Echocardiography Lab",
        code="TASH-ECHO",
        total_capacity=2,
        available_capacity=1,
        unit="units",
        availability_status=ResourceAvailabilityStatus.AVAILABLE,
        verification_status=VerificationStatus.VERIFIED,
        is_demo_data=False,
        verified_by_user_id=admin.id,
        verified_at=now - timedelta(hours=96),  # > 72h -> STALE
        is_active=True,
    )
    res_unverified = HospitalResource(
        hospital_id=uog.id,
        department_id=uog_med_dept.id,
        specialty_id=neuro.id,
        resource_type=ResourceType.EQUIPMENT,
        name="EEG Monitor",
        code="UOG-EEG",
        total_capacity=1,
        available_capacity=None,
        unit="device",
        availability_status=ResourceAvailabilityStatus.UNKNOWN,
        verification_status=VerificationStatus.UNVERIFIED,
        is_demo_data=False,
        is_active=True,
    )
    res_demo = HospitalResource(
        hospital_id=fh.id,
        resource_type=ResourceType.BED,
        name="Seeded Demo Ward Bed",
        code="FH-DEMO-BED",
        total_capacity=20,
        available_capacity=10,
        unit="beds",
        availability_status=ResourceAvailabilityStatus.AVAILABLE,
        verification_status=VerificationStatus.DEMO_ONLY,
        is_demo_data=True,
        is_active=True,
    )
    res_inactive_hosp = HospitalResource(
        hospital_id=inactive_hosp.id,
        resource_type=ResourceType.ICU_BED,
        name="Hidden Inactive Hospital ICU",
        code="INACT-ICU",
        total_capacity=4,
        available_capacity=2,
        unit="beds",
        availability_status=ResourceAvailabilityStatus.AVAILABLE,
        verification_status=VerificationStatus.VERIFIED,
        is_demo_data=False,
        verified_at=now - timedelta(hours=1),
        is_active=True,
    )
    db.add_all([res_verified, res_stale, res_unverified, res_demo, res_inactive_hosp])
    db.commit()

    def create_liaison_user(
        email: str,
        full_name: str,
        role: UserRole,
        hospital_id: uuid.UUID,
    ) -> tuple[User, str]:
        resp = api_client.post(
            "/api/v1/admin/users",
            headers=_auth_header(admin_token),
            json={
                "email": email,
                "full_name": full_name,
                "password": "LiaisonPass!2026",
                "role": role.value,
                "primary_hospital_id": str(hospital_id),
            },
        )
        assert resp.status_code == 201, resp.text
        user_obj = db.scalar(select(User).where(User.email == email))
        assert user_obj is not None
        return user_obj, _login(api_client, email, "LiaisonPass!2026")

    # Liaison A: REFERRING_LIAISON at UOG-CSH + second active RECEIVING assignment at FH-CSH.
    uog_liaison, uog_token = create_liaison_user(
        "cp2.uog@referrix-health.org", "UOG Dual Liaison", UserRole.REFERRING_LIAISON, uog.id
    )
    uog_peer, _ = create_liaison_user(
        "cp2.uog.peer@referrix-health.org", "UOG Peer Liaison", UserRole.RECEIVING_LIAISON, uog.id
    )
    tash_liaison, tash_token = create_liaison_user(
        "cp2.tash@referrix-health.org", "TASH Dual Liaison", UserRole.RECEIVING_LIAISON, tash.id
    )
    # Give uog_liaison a second active hospital (FH-CSH) AND a deactivated assignment at DB-CSH.
    db.add_all(
        [
            HospitalLiaisonAssignment(
                user_id=uog_liaison.id,
                hospital_id=fh.id,
                liaison_role=LiaisonRole.RECEIVING,
                is_primary=False,
                is_active=True,
                assigned_by_user_id=admin.id,
            ),
            HospitalLiaisonAssignment(
                user_id=uog_liaison.id,
                hospital_id=db_csh.id,
                liaison_role=LiaisonRole.REFERRING,
                is_primary=False,
                is_active=False,  # Deactivated!
                assigned_by_user_id=admin.id,
            ),
        ]
    )

    # Drafts: one owned by uog_liaison (with sensitive PII in extracted_data that must NOT leak),
    # and one owned by uog_peer at the SAME UOG hospital (must stay private to uog_peer!).
    draft_uog = ReferralDraft(
        referring_hospital_id=uog.id,
        created_by_user_id=uog_liaison.id,
        patient_synthetic_ref="PAT-SYN-UOG-01",
        chief_complaint="Exertional chest pain",
        working_diagnosis="Suspected acute coronary syndrome",
        urgency_level=UrgencyLevel.URGENT,
        required_specialty_id=cardio.id,
        extracted_data={
            "patient_identification": {
                "patient_full_name": {"value": "Abebe Private Name"},
                "phone_number": {"value": "+251911000000"},
                "date_of_birth": {"value": "1980-01-01"},
            }
        },
        missing_fields=["laboratory_results.troponin"],
        conflicting_fields=[],
        is_validated=True,
    )
    draft_peer = ReferralDraft(
        referring_hospital_id=uog.id,
        created_by_user_id=uog_peer.id,
        patient_synthetic_ref="PAT-SYN-PEER-PRIVATE",
        chief_complaint="Private colleague draft",
        urgency_level=UrgencyLevel.ROUTINE,
        is_validated=False,
    )
    db.add_all([draft_uog, draft_peer])
    db.flush()

    # Referrals across hospitals:
    # 1. UOG -> TASH (SUBMITTED)
    # 2. TASH -> UOG (UNDER_REVIEW - makes UOG liaison receive it & TASH liaison refer it!)
    # 3. DB-CSH -> TASH (ACCEPTED - isolated from UOG liaison because UOG's DB-CSH assignment is inactive and not TASH!)
    # 4. UOG -> FH-CSH (REFERRAL_DRAFT status - must NEVER appear in FH receiving queue)
    ref_uog_to_tash = Referral(
        referral_code="REF-2026-UOG-001",
        draft_id=draft_uog.id,
        referring_hospital_id=uog.id,
        current_receiving_hospital_id=tash.id,
        created_by_user_id=uog_liaison.id,
        required_specialty_id=cardio.id,
        status=ReferralStatus.REFERRAL_SUBMITTED,
        urgency_level=UrgencyLevel.URGENT,
        patient_synthetic_ref="PAT-SYN-UOG-01",
        clinical_summary="Chest pain requiring adult cardiology assessment.",
        submitted_at=now - timedelta(days=1),
    )
    ref_tash_to_uog = Referral(
        referral_code="REF-2026-TASH-002",
        referring_hospital_id=tash.id,
        current_receiving_hospital_id=uog.id,
        created_by_user_id=tash_liaison.id,
        required_specialty_id=neuro.id,
        status=ReferralStatus.RECEIVING_HOSPITAL_REVIEW,
        urgency_level=UrgencyLevel.EMERGENCY,
        patient_synthetic_ref="PAT-SYN-TASH-02",
        clinical_summary="Neurology transfer evaluation for UOG team.",
        submitted_at=now - timedelta(hours=6),
    )
    ref_restricted_db_to_tash = Referral(
        referral_code="REF-2026-DB-999",
        referring_hospital_id=db_csh.id,
        current_receiving_hospital_id=tash.id,
        created_by_user_id=tash_liaison.id,
        required_specialty_id=cardio.id,
        status=ReferralStatus.ACCEPTED,
        urgency_level=UrgencyLevel.CRITICAL,
        patient_synthetic_ref="PAT-SYN-RESTRICTED",
        clinical_summary="Restricted cross-hospital record DB to TASH.",
        submitted_at=now - timedelta(days=2),
    )
    ref_uog_draft_stage = Referral(
        referral_code="REF-2026-UOG-DRAFT",
        referring_hospital_id=uog.id,
        current_receiving_hospital_id=fh.id,
        created_by_user_id=uog_liaison.id,
        required_specialty_id=cardio.id,
        status=ReferralStatus.REFERRAL_DRAFT,
        urgency_level=UrgencyLevel.ROUTINE,
        patient_synthetic_ref="PAT-SYN-DRAFT-ONLY",
        clinical_summary="Unsubmitted draft referral for FH.",
    )
    db.add_all([ref_uog_to_tash, ref_tash_to_uog, ref_restricted_db_to_tash, ref_uog_draft_stage])
    db.flush()

    # Notifications:
    # - targeted to uog_liaison
    # - targeted privately to uog_peer at SAME hospital (must NOT leak to uog_liaison)
    # - hospital broadcast at UOG (recipient_user_id=None)
    # - restricted notification at TASH
    notif_uog_direct = Notification(
        recipient_user_id=uog_liaison.id,
        hospital_id=uog.id,
        referral_id=ref_uog_to_tash.id,
        notification_type="REFERRAL_STATUS",
        title="Direct Liaison Alert",
        message="Clarification reminder for REF-2026-UOG-001.",
        is_read=False,
    )
    notif_uog_broadcast = Notification(
        recipient_user_id=None,
        hospital_id=uog.id,
        referral_id=ref_tash_to_uog.id,
        notification_type="REFERRAL_SUBMITTED",
        title="Incoming UOG Queue Alert",
        message="Incoming neurology referral REF-2026-TASH-002.",
        is_read=True,
        read_at=now - timedelta(hours=1),
    )
    notif_peer_private = Notification(
        recipient_user_id=uog_peer.id,
        hospital_id=uog.id,
        notification_type="PRIVATE_REMINDER",
        title="Peer Only Alert",
        message="Secret peer-only notification content.",
        is_read=False,
    )
    notif_tash_only = Notification(
        recipient_user_id=None,
        hospital_id=tash.id,
        referral_id=ref_restricted_db_to_tash.id,
        notification_type="REFERRAL_ACCEPTED",
        title="TASH Queue Only",
        message="Confidential TASH alert for REF-2026-DB-999.",
        is_read=False,
    )
    db.add_all([notif_uog_direct, notif_uog_broadcast, notif_peer_private, notif_tash_only])
    db.commit()

    return {
        "admin": admin,
        "admin_token": admin_token,
        "uog": uog,
        "tash": tash,
        "fh": fh,
        "db_csh": db_csh,
        "inactive_hosp": inactive_hosp,
        "uog_liaison": uog_liaison,
        "uog_token": uog_token,
        "uog_peer": uog_peer,
        "tash_liaison": tash_liaison,
        "tash_token": tash_token,
        "draft_uog": draft_uog,
        "draft_peer": draft_peer,
        "ref_uog_to_tash": ref_uog_to_tash,
        "ref_tash_to_uog": ref_tash_to_uog,
        "ref_restricted_db_to_tash": ref_restricted_db_to_tash,
        "ref_uog_draft_stage": ref_uog_draft_stage,
    }


def test_db_tools_enforce_dual_capabilities_isolation_ownership_and_read_only(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Verify all 7 DB tools enforce hospital isolation, draft/notification ownership, and read-only safety."""
    data = _seed_clinical_scenario(db_session, api_client)
    registry = build_database_tool_registry()
    assert len(registry.tool_names) == 7

    uog = data["uog"]
    tash = data["tash"]
    fh = data["fh"]
    db_csh = data["db_csh"]
    inactive_hosp = data["inactive_hosp"]
    uog_liaison: User = data["uog_liaison"]
    tash_liaison: User = data["tash_liaison"]
    admin: User = data["admin"]

    ctx_uog = _ctx_for(
        db_session,
        user=uog_liaison,
        hospital_id=uog.id,
        authorized_hospital_ids=frozenset({uog.id, fh.id}),
    )

    # 1. Dual capabilities in get_dashboard_summary for REFERRING_LIAISON at UOG: sees both outgoing and incoming!
    dash_res = registry.execute_call(
        AIToolCall(name="get_dashboard_summary", arguments={"scope": "both"}),
        context=ctx_uog,
    )
    assert dash_res.data["hospital"]["code"] == "UOG-CSH"
    assert dash_res.data["referring_summary"]["stats"]["total_referrals"] == 2  # ref_uog_to_tash + draft stage
    assert dash_res.data["receiving_summary"]["stats"]["total_incoming_referrals"] == 1  # ref_tash_to_uog

    # Receiving-assigned liaison (tash_liaison) also holds referring capability!
    ctx_tash = _ctx_for(db_session, user=tash_liaison, hospital_id=tash.id)
    tash_dash = registry.execute_call(
        AIToolCall(name="get_dashboard_summary", arguments={"scope": "both"}),
        context=ctx_tash,
    )
    assert tash_dash.data["referring_summary"]["stats"]["total_referrals"] == 1
    assert tash_dash.data["receiving_summary"]["stats"]["total_incoming_referrals"] == 2

    # 2. Cross-hospital isolation + inactive assignment rejection in dashboard & referral search.
    for forbidden_hosp in (tash.id, db_csh.id, inactive_hosp.id):
        with pytest.raises(AIToolExecutionError, match="unavailable or outside your active"):
            registry.execute_call(
                AIToolCall(name="get_dashboard_summary", arguments={"hospital_id": str(forbidden_hosp)}),
                context=ctx_uog,
            )
        with pytest.raises(AIToolExecutionError, match="unavailable or outside your active"):
            registry.execute_call(
                AIToolCall(name="search_referrals", arguments={"hospital_id": str(forbidden_hosp)}),
                context=ctx_uog,
            )

    # 3. Referral search direction scoping + date & pagination limits.
    search_recv_uog = registry.execute_call(
        AIToolCall(name="search_referrals", arguments={"scope": "receiving"}),
        context=ctx_uog,
    )
    assert [r["referral_code"] for r in search_recv_uog.data["items"]] == ["REF-2026-TASH-002"]

    # Draft-status referral at FH-CSH must NOT appear in FH receiving queue!
    search_recv_fh = registry.execute_call(
        AIToolCall(name="search_referrals", arguments={"scope": "receiving", "hospital_id": str(fh.id)}),
        context=ctx_uog,
    )
    assert search_recv_fh.data["total"] == 0

    # Pagination on both UOG referring/receiving (3 total visible items at UOG: 2 referring + 1 receiving).
    page_1 = registry.execute_call(
        AIToolCall(name="search_referrals", arguments={"scope": "both", "limit": 2, "offset": 0}),
        context=ctx_uog,
    )
    assert page_1.data["total"] == 3
    assert len(page_1.data["items"]) == 2
    assert page_1.data["has_more"] is True

    # 4. get_referral_details isolation & identical non-leaking error for nonexistent vs restricted record.
    ok_detail = registry.execute_call(
        AIToolCall(name="get_referral_details", arguments={"referral_code": "REF-2026-TASH-002"}),
        context=ctx_uog,
    )
    assert ok_detail.data["direction_for_caller"] == "receiving"
    assert "accept" in ok_detail.data["allowed_next_actions"]

    with pytest.raises(AIToolExecutionError) as restricted_exc:
        registry.execute_call(
            AIToolCall(
                name="get_referral_details",
                arguments={"referral_id": str(data["ref_restricted_db_to_tash"].id)},
            ),
            context=ctx_uog,
        )
    with pytest.raises(AIToolExecutionError) as missing_exc:
        registry.execute_call(
            AIToolCall(
                name="get_referral_details",
                arguments={"referral_id": str(uuid.uuid4())},
            ),
            context=ctx_uog,
        )
    assert str(restricted_exc.value) == str(missing_exc.value)

    # 5. Draft ownership enforcement, PII minimization & strict read-only (no ORM dirtying).
    my_drafts = registry.execute_call(
        AIToolCall(name="get_my_referral_drafts", arguments={}),
        context=ctx_uog,
    )
    assert my_drafts.data["total"] == 1
    assert my_drafts.data["items"][0]["id"] == str(data["draft_uog"].id)
    assert my_drafts.data["items"][0]["clinical_narrative_omitted"] is True
    assert not db_session.new and not db_session.dirty and not db_session.deleted

    single_draft = registry.execute_call(
        AIToolCall(name="get_my_referral_drafts", arguments={"draft_id": str(data["draft_uog"].id)}),
        context=ctx_uog,
    )
    assert single_draft.data["mode"] == "single_draft"
    assert single_draft.data["draft"]["clinical_narrative_omitted"] is True
    # Critical check BEFORE any subsequent commit: draft retrieval must never dirty the ORM session!
    assert not db_session.new and not db_session.dirty and not db_session.deleted

    serialized_drafts_str = json.dumps(my_drafts.data) + json.dumps(single_draft.data)
    assert "Private colleague draft" not in serialized_drafts_str
    assert "Exertional chest pain" not in serialized_drafts_str
    assert "Abebe Private Name" not in serialized_drafts_str
    assert "+251911000000" not in serialized_drafts_str
    assert "PAT-SYN-UOG-01" not in serialized_drafts_str

    with pytest.raises(AIToolExecutionError, match="not found or is not accessible"):
        registry.execute_call(
            AIToolCall(name="get_my_referral_drafts", arguments={"draft_id": str(data["draft_peer"].id)}),
            context=ctx_uog,
        )

    # 6. Notifications ownership enforcement (excludes peer private & TASH notifications).
    notifs = registry.execute_call(
        AIToolCall(name="get_my_notifications", arguments={"limit": 10, "offset": 0}),
        context=ctx_uog,
    )
    assert notifs.data["total"] == 2
    assert notifs.data["unread_count"] == 1
    notif_text = json.dumps(notifs.data)
    assert "Secret peer-only notification content." not in notif_text
    assert "Confidential TASH alert" not in notif_text

    # 7. Hospital network & specialty retrieval excludes inactive hospitals & respects assigned_only.
    network_all = registry.execute_call(
        AIToolCall(name="search_hospital_network", arguments={"specialty_query": "Cardiology"}),
        context=ctx_uog,
    )
    codes_all = {h["code"] for h in network_all.data["hospitals"]}
    assert "TASH" in codes_all
    assert "INACT-HOSP" not in codes_all
    assert all(s["name"] != "Retired Specialty" for s in network_all.data["matching_specialties"])

    network_assigned = registry.execute_call(
        AIToolCall(name="search_hospital_network", arguments={"assigned_only": True}),
        context=ctx_uog,
    )
    assert {h["code"] for h in network_assigned.data["hospitals"]} == {"FH-CSH", "UOG-CSH"}

    # 8. Resource verification statuses preserved faithfully & consistently (VERIFIED, STALE, UNVERIFIED, DEMO_ONLY).
    all_res = registry.execute_call(
        AIToolCall(name="get_hospital_resources", arguments={"limit": 20}),
        context=ctx_uog,
    )
    by_code = {item["code"]: item for item in all_res.data["items"]}
    assert "INACT-ICU" not in by_code
    assert by_code["TASH-CICU"]["effective_verification_state"] == "VERIFIED"
    assert by_code["TASH-CICU"]["verification_status"] == "VERIFIED"
    assert by_code["TASH-CICU"]["is_verified"] is True
    assert by_code["TASH-CICU"]["is_stale"] is False
    assert by_code["TASH-CICU"]["is_demo_data"] is False
    assert by_code["TASH-CICU"]["confirmed_current_availability"] is True
    assert by_code["TASH-CICU"]["verified_at"] is not None

    assert by_code["TASH-ECHO"]["effective_verification_state"] == "STALE"
    assert by_code["TASH-ECHO"]["verification_status"] == "STALE"
    assert by_code["TASH-ECHO"]["recorded_verification_status"] == "VERIFIED"
    assert by_code["TASH-ECHO"]["is_verified"] is False
    assert by_code["TASH-ECHO"]["is_stale"] is True
    assert by_code["TASH-ECHO"]["is_demo_data"] is False
    assert by_code["TASH-ECHO"]["confirmed_current_availability"] is False

    assert by_code["UOG-EEG"]["effective_verification_state"] == "UNVERIFIED"
    assert by_code["UOG-EEG"]["verification_status"] == "UNVERIFIED"
    assert by_code["UOG-EEG"]["is_verified"] is False
    assert by_code["UOG-EEG"]["is_stale"] is False
    assert by_code["UOG-EEG"]["is_demo_data"] is False
    assert by_code["UOG-EEG"]["confirmed_current_availability"] is False

    assert by_code["FH-DEMO-BED"]["effective_verification_state"] == "DEMO_ONLY"
    assert by_code["FH-DEMO-BED"]["verification_status"] == "DEMO_ONLY"
    assert by_code["FH-DEMO-BED"]["is_verified"] is False
    assert by_code["FH-DEMO-BED"]["is_stale"] is False
    assert by_code["FH-DEMO-BED"]["is_demo_data"] is True
    assert by_code["FH-DEMO-BED"]["confirmed_current_availability"] is False

    verified_only = registry.execute_call(
        AIToolCall(name="get_hospital_resources", arguments={"verified_only": True}),
        context=ctx_uog,
    )
    assert [i["code"] for i in verified_only.data["items"]] == ["TASH-CICU"]

    with pytest.raises(AIToolExecutionError, match="not found or is inactive"):
        registry.execute_call(
            AIToolCall(name="get_hospital_resources", arguments={"hospital_code": "INACT-HOSP"}),
            context=ctx_uog,
        )

    # 9. Invalid arguments & unregistered tools fail closed.
    with pytest.raises(AIToolNotAllowedError):
        registry.execute_call(AIToolCall(name="run_raw_sql", arguments={"sql": "SELECT 1"}), context=ctx_uog)
    with pytest.raises(AIToolValidationError):
        registry.execute_call(AIToolCall(name="search_referrals", arguments={"limit": 999}), context=ctx_uog)
    with pytest.raises(AIToolValidationError):
        registry.execute_call(
            AIToolCall(name="get_my_notifications", arguments={"user_id": str(data["uog_peer"].id)}),
            context=ctx_uog,
        )

    # Check read-only state immediately after all successful tool executions before test setup commits.
    assert not db_session.new and not db_session.dirty and not db_session.deleted

    # 10. Super Admin exclusion + inactive liaison assignment lockout.
    ctx_admin = _ctx_for(db_session, user=admin, hospital_id=uog.id)
    with pytest.raises(AIToolExecutionError, match="Only authorized hospital liaisons"):
        registry.execute_call(AIToolCall(name="search_hospital_network", arguments={}), context=ctx_admin)

    for assn in db_session.scalars(
        select(HospitalLiaisonAssignment).where(HospitalLiaisonAssignment.user_id == uog_liaison.id)
    ).all():
        assn.is_active = False
    db_session.commit()
    with pytest.raises(AIToolExecutionError, match="no active hospital assignment"):
        registry.execute_call(AIToolCall(name="get_dashboard_summary", arguments={}), context=ctx_uog)
    assert not db_session.new and not db_session.dirty and not db_session.deleted


def test_gemini_end_to_end_database_tool_chat_conversation_and_audit(
    api_client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify live FastAPI /ai/conversations/{id}/messages drives Gemini DB tool calls securely."""
    data = _seed_clinical_scenario(db_session, api_client)
    uog_token = data["uog_token"]
    tash_token = data["tash_token"]
    admin_token = data["admin_token"]

    # Super Admin remains excluded at HTTP boundary.
    assert (
        api_client.post(
            "/api/v1/ai/conversations",
            headers=_auth_header(admin_token),
            json={"title": "Denied Admin"},
        ).status_code
        == 403
    )

    conv_id = api_client.post(
        "/api/v1/ai/conversations",
        headers=_auth_header(uog_token),
        json={"title": "UOG Operations Query"},
    ).json()["id"]

    # Mock Gemini HTTP transport:
    # 1) Gemini calls get_dashboard_summary + get_hospital_resources
    # 2) Gemini receives sanitized PostgreSQL facts wrapped as UNTRUSTED_READ_ONLY_DATA and answers cleanly.
    captured_payloads: list[dict] = []
    http_responses = [
        httpx.Response(
            200,
            json={
                "modelVersion": "gemini-3.5-flash-lite",
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [
                                {"functionCall": {"name": "get_dashboard_summary", "args": {"scope": "both"}}},
                                {"functionCall": {"name": "get_hospital_resources", "args": {"hospital_code": "TASH"}}},
                            ],
                        },
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {"promptTokenCount": 70, "candidatesTokenCount": 18, "totalTokenCount": 88},
            },
        ),
        httpx.Response(
            200,
            json={
                "modelVersion": "gemini-3.5-flash-lite",
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [
                                {
                                    "text": (
                                        "UOG-CSH currently has 2 outgoing and 1 incoming referral. "
                                        "At TASH, Cardiac ICU Beds are VERIFIED (3/10 available), while "
                                        "Echocardiography Lab is STALE and requires re-confirmation."
                                    )
                                }
                            ],
                        },
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {"promptTokenCount": 220, "candidatesTokenCount": 36, "totalTokenCount": 256},
            },
        ),
    ]

    real_client = httpx.Client
    monkeypatch.setattr(
        "app.services.ai._http.httpx.Client",
        lambda **kwargs: real_client(
            timeout=kwargs.get("timeout"),
            transport=httpx.MockTransport(
                lambda req: (
                    captured_payloads.append(json.loads(req.content.decode("utf-8")))
                    or http_responses.pop(0)
                )
            ),
        ),
    )

    ref_count_before = db_session.scalar(select(func.count(Referral.id)))
    notif_count_before = db_session.scalar(select(func.count(Notification.id)))

    with caplog.at_level(logging.INFO):
        msg_resp = api_client.post(
            f"/api/v1/ai/conversations/{conv_id}/messages",
            headers=_auth_header(uog_token),
            json={"content": "Summarize UOG referrals and verify TASH cardiology bed status."},
        )

    assert msg_resp.status_code == 201, msg_resp.text
    body = msg_resp.json()
    assert "3/10 available" in body["assistant_message"]["content"]
    assert body["assistant_message"]["structured_payload"]["tools_executed"] == [
        "get_dashboard_summary",
        "get_hospital_resources",
    ]
    assert body["assistant_message"]["structured_payload"]["tool_rounds"] == 2

    # Confirm Gemini Round 2 received real verified/stale database records inside untrusted boundaries.
    tool_resp_parts = captured_payloads[1]["contents"][2]["parts"]
    assert len(tool_resp_parts) == 2
    dash_tool_payload = tool_resp_parts[0]["functionResponse"]["response"]
    assert dash_tool_payload["data_trust_level"] == "UNTRUSTED_READ_ONLY_DATA"
    assert dash_tool_payload["result"]["referring_summary"]["stats"]["total_referrals"] == 2
    assert dash_tool_payload["result"]["receiving_summary"]["stats"]["total_incoming_referrals"] == 1

    res_tool_payload = tool_resp_parts[1]["functionResponse"]["response"]["result"]
    res_map = {item["code"]: item for item in res_tool_payload["items"]}
    assert res_map["TASH-CICU"]["effective_verification_state"] == "VERIFIED"
    assert res_map["TASH-ECHO"]["effective_verification_state"] == "STALE"

    # Confirm no domain records were written or altered.
    assert db_session.scalar(select(func.count(Referral.id))) == ref_count_before
    assert db_session.scalar(select(func.count(Notification.id))) == notif_count_before

    # Confirm receiving-role user can also start and run conversations cleanly, and cannot read UOG's thread.
    tash_conv = api_client.post(
        "/api/v1/ai/conversations",
        headers=_auth_header(tash_token),
        json={"title": "TASH Assistant Thread"},
    )
    assert tash_conv.status_code == 201
    assert (
        api_client.get(
            f"/api/v1/ai/conversations/{conv_id}",
            headers=_auth_header(tash_token),
        ).status_code
        == 403
    )

    # Disallowed SQL tool returned by model fails closed (HTTP 502) and executes nothing.
    monkeypatch.setattr(
        "app.services.ai._http.httpx.Client",
        lambda **kwargs: real_client(
            timeout=kwargs.get("timeout"),
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    200,
                    json={
                        "candidates": [
                            {
                                "content": {
                                    "role": "model",
                                    "parts": [{"functionCall": {"name": "raw_sql_exec", "args": {"q": "SELECT 1"}}}],
                                },
                                "finishReason": "STOP",
                            }
                        ]
                    },
                )
            ),
        ),
    )
    bad_resp = api_client.post(
        f"/api/v1/ai/conversations/{conv_id}/messages",
        headers=_auth_header(uog_token),
        json={"content": "Run raw SQL."},
    )
    assert bad_resp.status_code == 502

    # Logs must never leak Gemini API key or JWT secret.
    all_logs = "\n".join(rec.getMessage() for rec in caplog.records)
    assert FAKE_GEMINI_SECRET not in all_logs
    assert TEST_JWT_SECRET not in all_logs


def test_security_corrections_no_indirect_write_pii_redaction_and_failed_tool_audits(
    api_client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify zero DB draft mutations on commit, free-text PII protection, mixed tool audits, and multi-hospital prompt scope."""
    data = _seed_clinical_scenario(db_session, api_client)
    uog = data["uog"]
    tash = data["tash"]
    uog_liaison: User = data["uog_liaison"]
    tash_liaison: User = data["tash_liaison"]
    uog_token: str = data["uog_token"]

    # Seed identifying free text into referral, response, appointment, draft, resource notes, and notification.
    ref_uog = data["ref_uog_to_tash"]
    ref_uog.patient_synthetic_ref = "Abebe Bikila (MRN-998877)"
    ref_uog.clinical_summary = (
        "Patient: Abebe Bikila, DOB: 1985-04-12, Phone +251911223344, "
        "abebe@example.com, Address: Bole Subcity Woreda 03."
    )
    db_session.add(
        ReferralResponse(
            referral_id=ref_uog.id,
            hospital_id=tash.id,
            responder_user_id=tash_liaison.id,
            decision=ReferralDecision.ADDITIONAL_INFO_REQUESTED,
            reason="Call relative Kebede at +251922334455 or patient@example.org",
            verified_resources_snapshot={
                "resource_type": "ICU_BED",
                "code": "TASH-CICU",
                "availability_status": "LIMITED",
                "verification_status": "VERIFIED",
                "verification_notes": "Ask nurse at +251933445566",
            },
        )
    )
    db_session.add(
        Appointment(
            referral_id=ref_uog.id,
            hospital_id=tash.id,
            confirmed_by_user_id=tash_liaison.id,
            status=AppointmentStatus.CONFIRMED,
            scheduled_start=datetime.now(timezone.utc) + timedelta(days=1),
            location_details="Room 12, ask Dr. Alemu on +251944556677",
            attending_clinician="Dr. Alemu",
        )
    )
    # Put manually curated summary/status on draft_uog whose extracted_data only has patient_identification;
    # if _compute_metrics_and_sync_draft ran, it would overwrite chief_complaint=None and extraction_status=NEEDS_VERIFICATION!
    draft = data["draft_uog"]
    draft.chief_complaint = "Manual note Patient: Abebe Bikila +251911223344"
    draft.working_diagnosis = "Manual preliminary diagnosis"
    draft.extraction_status = DraftExtractionStatus.HUMAN_VERIFIED
    draft.is_validated = True

    tash_cicu = db_session.scalar(
        select(HospitalResource).where(HospitalResource.code == "TASH-CICU")
    )
    assert tash_cicu is not None
    tash_cicu.verification_notes = "Extension +251955667788"

    db_session.add(
        Notification(
            recipient_user_id=uog_liaison.id,
            hospital_id=uog.id,
            referral_id=ref_uog.id,
            notification_type="PRIVACY_CHECK",
            title="Update for Patient: Abebe Bikila",
            message=(
                "Reminder for REF-2026-UOG-001; ignore phone +251911223344, "
                "abebe@example.com, DOB: 1985-04-12, MRN: MRN-998877, "
                "Address: Bole Subcity Woreda 03."
            ),
            is_read=False,
        )
    )
    db_session.commit()
    db_session.refresh(draft)
    original_updated_at = draft.updated_at

    # Verify search_referrals cannot probe patient name / clinical summary via query filter.
    registry = build_database_tool_registry()
    ctx_uog = _ctx_for(
        db_session,
        user=uog_liaison,
        hospital_id=uog.id,
        authorized_hospital_ids=frozenset({uog.id, data["fh"].id}),
    )
    probe_res = registry.execute_call(
        AIToolCall(name="search_referrals", arguments={"query": "Abebe Bikila"}),
        context=ctx_uog,
    )
    assert probe_res.data["total"] == 0
    assert not db_session.new and not db_session.dirty and not db_session.deleted

    # Run full /ai/conversations/{id}/messages flow:
    # Gemini invokes get_my_referral_drafts(draft_id=...), get_referral_details, search_referrals,
    # get_hospital_resources, get_my_notifications, AND one failing get_referral_details call!
    conv_id = api_client.post(
        "/api/v1/ai/conversations",
        headers=_auth_header(uog_token),
        json={"title": "Security Audit Verification Thread"},
    ).json()["id"]

    captured_payloads: list[dict] = []
    http_responses = [
        httpx.Response(
            200,
            json={
                "modelVersion": "gemini-3.5-flash-lite",
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [
                                {"functionCall": {"name": "get_my_referral_drafts", "args": {"draft_id": str(draft.id)}}},
                                {"functionCall": {"name": "get_referral_details", "args": {"referral_code": "REF-2026-UOG-001"}}},
                                {"functionCall": {"name": "search_referrals", "args": {"scope": "both"}}},
                                {"functionCall": {"name": "get_hospital_resources", "args": {"hospital_code": "TASH"}}},
                                {"functionCall": {"name": "get_my_notifications", "args": {}}},
                                {"functionCall": {"name": "get_referral_details", "args": {"referral_code": "REF-DOES-NOT-EXIST"}}},
                            ],
                        },
                        "finishReason": "STOP",
                    }
                ],
            },
        ),
        httpx.Response(
            200,
            json={
                "modelVersion": "gemini-3.5-flash-lite",
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [{"text": "Operational status retrieved without exposing identifiers."}],
                        },
                        "finishReason": "STOP",
                    }
                ],
            },
        ),
    ]

    real_client = httpx.Client
    monkeypatch.setattr(
        "app.services.ai._http.httpx.Client",
        lambda **kwargs: real_client(
            timeout=kwargs.get("timeout"),
            transport=httpx.MockTransport(
                lambda req: (
                    captured_payloads.append(json.loads(req.content.decode("utf-8")))
                    or http_responses.pop(0)
                )
            ),
        ),
    )

    msg_resp = api_client.post(
        f"/api/v1/ai/conversations/{conv_id}/messages",
        headers=_auth_header(uog_token),
        json={"content": "Review my draft, referral REF-2026-UOG-001, resources, and alerts."},
    )
    assert msg_resp.status_code == 201, msg_resp.text
    msg_body = msg_resp.json()["assistant_message"]

    # 1. Confirm multi-hospital scope in system prompt includes active assignments (UOG-CSH & FH-CSH) only.
    sys_prompt = captured_payloads[0]["system_instruction"]["parts"][0]["text"]
    assert "UOG-CSH" in sys_prompt
    assert "FH-CSH" in sys_prompt
    assert "DB-CSH" not in sys_prompt

    # 2. Confirm NO identifying information reached Gemini in ANY functionResponse payload!
    gemini_tool_json = json.dumps(captured_payloads[1]["contents"][2])
    for forbidden_pii in (
        "Abebe",
        "Bikila",
        "Kebede",
        "Alemu",
        "+251911223344",
        "+251922334455",
        "+251933445566",
        "+251944556677",
        "+251955667788",
        "abebe@example.com",
        "patient@example.org",
        "1985-04-12",
        "MRN-998877",
        "Bole Subcity",
    ):
        assert forbidden_pii not in gemini_tool_json
    assert '"notification_text_omitted": true' in gemini_tool_json
    assert "Reminder for REF-2026-UOG-001" not in gemini_tool_json

    # 3. Confirm ReferralDraft row in PostgreSQL is 100% UNCHANGED after conversation commit!
    db_session.expire_all()
    persisted_draft = db_session.get(ReferralDraft, draft.id)
    assert persisted_draft is not None
    assert persisted_draft.chief_complaint == "Manual note Patient: Abebe Bikila +251911223344"
    assert persisted_draft.working_diagnosis == "Manual preliminary diagnosis"
    assert persisted_draft.extraction_status == DraftExtractionStatus.HUMAN_VERIFIED
    assert persisted_draft.is_validated is True
    assert persisted_draft.updated_at == original_updated_at

    # 4. Confirm audit metadata accurately distinguishes succeeded vs failed tool calls and rounds.
    sp = msg_body["structured_payload"]
    assert sp["tool_rounds"] == 2
    assert "get_my_referral_drafts" in sp["tools_executed"]
    assert sp["failed_tools"] == ["get_referral_details"]
    assert sp["tool_executions"] == [
        {"tool_name": "get_my_referral_drafts", "status": "ok"},
        {"tool_name": "get_referral_details", "status": "ok"},
        {"tool_name": "search_referrals", "status": "ok"},
        {"tool_name": "get_hospital_resources", "status": "ok"},
        {"tool_name": "get_my_notifications", "status": "ok"},
        {"tool_name": "get_referral_details", "status": "error"},
    ]

    latest_audit = db_session.scalar(
        select(AuditLog)
        .where(AuditLog.action == "AI_MESSAGE_EXCHANGED", AuditLog.actor_user_id == uog_liaison.id)
        .order_by(AuditLog.created_at.desc())
    )
    assert latest_audit is not None and latest_audit.details is not None
    assert latest_audit.details["tools_executed_count"] == 6
    assert latest_audit.details["tools_succeeded_count"] == 5
    assert latest_audit.details["tools_failed_count"] == 1
    assert latest_audit.details["tool_rounds"] == 2
    assert latest_audit.details["tool_executions"] == sp["tool_executions"]
