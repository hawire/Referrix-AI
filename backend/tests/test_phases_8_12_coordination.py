"""Phases 8-12 integration tests: PDF documents, resource matching, workflow, rerouting, coordination."""

from datetime import datetime, timedelta, timezone
import uuid
import zlib

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.endpoints.ai_conversations import get_optional_ai_provider
from app.core.config import Settings, get_settings
from app.db.seed import seed_hospitals
from app.db.session import dispose_engine, init_engine
from app.main import app
from app.models import (
    Appointment,
    Hospital,
    HospitalResource,
    Notification,
    Referral,
    ReferralDestinationAttempt,
    ReferralDocument,
    ReferralStatus,
    Specialty,
)
from app.services.ai.base import (
    AIChatTurn,
    AICompletionRequest,
    AICompletionResponse,
    AIProviderClient,
    AIStructuredCompletionRequest,
    AIStructuredCompletionResponse,
    AITokenUsage,
)
from app.services.user_service import create_initial_super_admin

TEST_JWT_SECRET = "test-only-referrix-phases-8-12-jwt-secret-min-32"


class _FakeWorkflowAIProvider(AIProviderClient):
    provider_name = "gemini"
    model_name = "gpt-4o-mini"

    def generate_chat_completion(self, request: AICompletionRequest) -> AICompletionResponse:
        return AICompletionResponse(
            content="Noted. Referral clinical presentation recorded.",
            provider_name=self.provider_name,
            model_name=self.model_name,
            finish_reason="STOP",
            usage=AITokenUsage(prompt_tokens=40, completion_tokens=15, total_tokens=55),
        )

    def generate_structured_completion(
        self,
        request: AIStructuredCompletionRequest,
    ) -> AIStructuredCompletionResponse:
        payload = {
            "patient_identification": {
                "patient_full_name": {"value": "Abebe Bikila Test", "source_message_sequences": [1], "certainty": "HIGH"},
                "age": {"value": "52 years", "source_message_sequences": [1], "certainty": "HIGH"},
                "sex": {"value": "MALE", "source_message_sequences": [1], "certainty": "HIGH"},
                "phone_number": {"value": "+251911000111", "source_message_sequences": [1], "certainty": "HIGH"},
            },
            "clinical_presentation": {
                "chief_complaint": {"value": "Acute chest pain requiring cardiology care", "source_message_sequences": [1], "certainty": "HIGH"},
                "presenting_symptoms": {"value": ["chest pain", "dyspnea"], "source_message_sequences": [1], "certainty": "HIGH"},
            },
            "vital_signs": {
                "blood_pressure": {
                    "value": {"value": "160/95", "unit": "mmHg", "original_text": "160/95"},
                    "source_message_sequences": [1],
                    "certainty": "HIGH",
                }
            },
            "referral_details": {
                "referral_reason": {"value": "Requires tertiary cardiology catheterization.", "source_message_sequences": [1], "certainty": "HIGH"},
                "requested_specialty": {"value": "Cardiology", "source_message_sequences": [1], "certainty": "HIGH"},
                "urgency_level": {"value": "URGENT", "source_message_sequences": [1], "certainty": "HIGH"},
            },
        }
        return AIStructuredCompletionResponse(
            parsed_payload=payload,
            provider_name=self.provider_name,
            model_name=self.model_name,
            finish_reason="STOP",
            usage=AITokenUsage(prompt_tokens=120, completion_tokens=90, total_tokens=210),
            structured_mode="json_schema",
        )


@pytest.fixture()
def api_client(
    test_database_url: str,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> TestClient:
    """FastAPI TestClient backed by isolated PostgreSQL DB and isolated temp storage directory."""
    dispose_engine()
    settings = Settings(
        _env_file=None,
        DATABASE_URL=test_database_url,
        TEST_DATABASE_URL=test_database_url,
        JWT_SECRET_KEY=TEST_JWT_SECRET,
        JWT_ALGORITHM="HS256",
        ACCESS_TOKEN_EXPIRE_MINUTES=30,
        STORAGE_ROOT=str(tmp_path / "private_storage"),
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
    app.dependency_overrides[get_optional_ai_provider] = lambda: _FakeWorkflowAIProvider()
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_optional_ai_provider, None)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _login(client: TestClient, email: str, password: str) -> str:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def _extract_pdf_text_blocks(pdf_bytes: bytes) -> str:
    """Inflate FlateDecode streams from PDF bytes for structural content assertions."""
    chunks: list[str] = []
    pos = 0
    while True:
        start = pdf_bytes.find(b"stream\n", pos)
        if start == -1:
            break
        end = pdf_bytes.find(b"\nendstream", start)
        if end == -1:
            break
        compressed = pdf_bytes[start + len(b"stream\n") : end]
        try:
            chunks.append(zlib.decompress(compressed).decode("latin-1", errors="ignore"))
        except zlib.error:
            pass
        pos = end + 10
    return "\n".join(chunks)


def test_complete_phases_8_through_12_referral_lifecycle(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Exercise Phase 8 PDFs, Phase 9 matching, Phase 10 workflow, Phase 11 reroute, Phase 12 coordination."""
    seed_hospitals(db_session)
    create_initial_super_admin(
        db_session,
        email="super.coord@referrix-health.org",
        full_name="Coordination Super Admin",
        password="SuperAdminPass!2026",
    )
    db_session.commit()

    admin_token = _login(api_client, "super.coord@referrix-health.org", "SuperAdminPass!2026")
    hospitals = {h.code: h for h in db_session.scalars(select(Hospital)).all()}
    uog = hospitals["UOG-CSH"]
    tash = hospitals["TASH"]
    fh = hospitals["FH-CSH"]
    dm = hospitals["DM-CSH"]

    # Seed Cardiology specialty + departments across TASH and FH-CSH (DM-CSH left without Cardiology)
    card_resp = api_client.post(
        "/api/v1/admin/specialties",
        headers=_auth(admin_token),
        json={"code": "CARD-TEST", "name": "Cardiology", "category": "Internal Medicine"},
    )
    assert card_resp.status_code == 201
    card_id = card_resp.json()["id"]

    tash_dept = api_client.post(
        f"/api/v1/admin/hospitals/{tash.id}/departments",
        headers=_auth(admin_token),
        json={"name": "Adult Cardiology", "specialty_id": card_id},
    )
    assert tash_dept.status_code == 201
    tash_dept_id = tash_dept.json()["id"]

    fh_dept = api_client.post(
        f"/api/v1/admin/hospitals/{fh.id}/departments",
        headers=_auth(admin_token),
        json={"name": "Heart Center", "specialty_id": card_id},
    )
    assert fh_dept.status_code == 201

    # Create liaisons at UOG-CSH (referring), TASH (receiving), FH-CSH (receiving), DM-CSH (unrelated)
    def create_liaison(email: str, name: str, role: str, hospital_id: uuid.UUID) -> str:
        res = api_client.post(
            "/api/v1/admin/users",
            headers=_auth(admin_token),
            json={
                "email": email,
                "full_name": name,
                "role": role,
                "password": "LiaisonPassword!2026",
                "primary_hospital_id": str(hospital_id),
            },
        )
        assert res.status_code == 201, res.text
        return _login(api_client, email, "LiaisonPassword!2026")

    ref_token = create_liaison("ref.uog@referrix.org", "UOG Referring", "REFERRING_LIAISON", uog.id)
    recv_tash_token = create_liaison("recv.tash@referrix.org", "TASH Receiving", "RECEIVING_LIAISON", tash.id)
    recv_fh_token = create_liaison("recv.fh@referrix.org", "FH Receiving", "RECEIVING_LIAISON", fh.id)
    recv_dm_token = create_liaison("recv.dm@referrix.org", "DM Receiving", "RECEIVING_LIAISON", dm.id)

    # PHASE 9 SETUP: TASH verifies Cardiology ICU capacity; FH-CSH registers unverified UNKNOWN capacity only
    tash_res = api_client.post(
        f"/api/v1/hospitals/{tash.id}/resources",
        headers=_auth(recv_tash_token),
        json={
            "department_id": tash_dept_id,
            "specialty_id": card_id,
            "resource_type": "ICU_BED",
            "name": "Cardiac ICU Beds",
            "total_capacity": 12,
            "available_capacity": 4,
            "unit": "beds",
            "availability_status": "AVAILABLE",
            "verify_now": True,
        },
    )
    assert tash_res.status_code == 201
    assert tash_res.json()["is_verified"] is True

    fh_res = api_client.post(
        f"/api/v1/hospitals/{fh.id}/resources",
        headers=_auth(recv_fh_token),
        json={
            "specialty_id": card_id,
            "resource_type": "BED",
            "name": "Cardiology Ward Beds",
            "availability_status": "AVAILABLE",
            "verify_now": False,  # Forces UNKNOWN until explicitly verified
        },
    )
    assert fh_res.status_code == 201
    assert fh_res.json()["is_verified"] is False
    assert fh_res.json()["availability_status"] == "UNKNOWN"

    # Cross-hospital resource mutation forbidden
    assert (
        api_client.post(
            f"/api/v1/hospitals/{fh.id}/resources",
            headers=_auth(recv_tash_token),
            json={"resource_type": "BED", "name": "Unauthorized Bed"},
        ).status_code
        == 403
    )

    # PHASE 7 -> PHASE 8: Create conversation, message, extract draft, generate & inspect A4 PDF
    conv_id = api_client.post(
        "/api/v1/ai/conversations",
        headers=_auth(ref_token),
        json={"title": "Cardiology Referral Lifecycle"},
    ).json()["id"]
    msg_res = api_client.post(
        f"/api/v1/ai/conversations/{conv_id}/messages",
        headers=_auth(ref_token),
        json={"content": "52-year-old male Abebe Bikila Test (+251911000111), BP 160/95, chest pain needing cardiology."},
    )
    assert msg_res.status_code == 201

    extract_res = api_client.post(f"/api/v1/ai/conversations/{conv_id}/extract", headers=_auth(ref_token))
    assert extract_res.status_code == 200
    draft_id = extract_res.json()["id"]

    # Phase 8: Generate v1 PDF
    doc_v1_res = api_client.post(f"/api/v1/referrals/drafts/{draft_id}/documents", headers=_auth(ref_token))
    assert doc_v1_res.status_code == 201
    doc_v1 = doc_v1_res.json()
    assert doc_v1["version"] == 1
    assert doc_v1["source_draft_version"] == 1
    assert doc_v1["is_current"] is True
    assert doc_v1["is_outdated"] is False

    # Download v1 PDF securely; check A4 headers, PDF structure, and clinical content
    dl_res = api_client.get(f"/api/v1/referrals/documents/{doc_v1['id']}/download", headers=_auth(ref_token))
    assert dl_res.status_code == 200
    assert dl_res.headers["content-type"] == "application/pdf"
    assert dl_res.headers["x-content-type-options"] == "nosniff"
    assert dl_res.content.startswith(b"%PDF-1.4")
    assert b"595.28 841.89" in dl_res.content
    inflated_text = _extract_pdf_text_blocks(dl_res.content)
    assert "Acute chest pain requiring cardiology care" in inflated_text
    assert "Page 1 of" in inflated_text

    # Before submission, receiving hospital liaison & Super Admin cannot download referring draft PDF
    assert (
        api_client.get(f"/api/v1/referrals/documents/{doc_v1['id']}/download", headers=_auth(recv_tash_token)).status_code
        == 403
    )
    assert (
        api_client.get(f"/api/v1/referrals/documents/{doc_v1['id']}/download", headers=_auth(admin_token)).status_code
        == 403
    )

    # Editing draft makes v1 outdated cleanly -> regenerate produces v2
    patch_res = api_client.patch(
        f"/api/v1/ai/referral-drafts/{draft_id}",
        headers=_auth(ref_token),
        json={"updates": [{"path": "referral_details.urgency_level", "value": "EMERGENCY", "mark_verified": True}]},
    )
    assert patch_res.status_code == 200
    list_docs_after_edit = api_client.get(f"/api/v1/referrals/drafts/{draft_id}/documents", headers=_auth(ref_token)).json()
    assert list_docs_after_edit["is_current_outdated"] is True
    assert list_docs_after_edit["current_draft_version"] == 2

    # PHASE 9: Run deterministic matching
    match_res = api_client.post(
        "/api/v1/matching/hospitals",
        headers=_auth(ref_token),
        json={"draft_id": draft_id, "include_unsuitable": True},
    )
    assert match_res.status_code == 200
    candidates = match_res.json()["candidates"]
    by_code = {c["hospital"]["code"]: c for c in candidates}
    assert by_code["TASH"]["availability_tier"] == "RECOMMENDED_VERIFIED"
    assert by_code["TASH"]["factor_breakdown"]["verified_resource_score"] > 0
    assert by_code["FH-CSH"]["availability_tier"] == "UNVERIFIED_CAPACITY"
    assert by_code["FH-CSH"]["factor_breakdown"]["verified_resource_score"] == 0.0
    assert any("UNKNOWN" in w or "UNVERIFIED" in w for w in by_code["FH-CSH"]["warnings"])
    assert by_code["DM-CSH"]["availability_tier"] == "UNSUITABLE"
    assert candidates[0]["hospital"]["code"] == "TASH"

    # Human confirms destination selection & regenerates PDF v2 with receiving hospital attached
    sel_res = api_client.post(
        f"/api/v1/referrals/drafts/{draft_id}/select-destination",
        headers=_auth(ref_token),
        json={"destination_hospital_id": str(tash.id)},
    )
    assert sel_res.status_code == 200
    doc_v2 = api_client.post(f"/api/v1/referrals/drafts/{draft_id}/documents", headers=_auth(ref_token)).json()
    assert doc_v2["version"] == 2
    assert doc_v2["is_outdated"] is False

    # Path traversal defense check on DB storage path
    db_doc_v2 = db_session.get(ReferralDocument, uuid.UUID(doc_v2["id"]))
    assert db_doc_v2 is not None
    orig_rel = db_doc_v2.storage_relative_path
    db_doc_v2.storage_relative_path = "../../outside.pdf"
    db_session.commit()
    assert api_client.get(f"/api/v1/referrals/documents/{doc_v2['id']}/download", headers=_auth(ref_token)).status_code == 422
    db_doc_v2.storage_relative_path = orig_rel
    db_session.commit()

    # PHASE 10: Referral submission & duplicate prevention
    assert (
        api_client.post(
            "/api/v1/referrals/submit",
            headers=_auth(ref_token),
            json={"draft_id": draft_id, "destination_hospital_id": str(tash.id), "confirm_information": False},
        ).status_code
        == 422
    )
    submit_res = api_client.post(
        "/api/v1/referrals/submit",
        headers=_auth(ref_token),
        json={
            "draft_id": draft_id,
            "destination_hospital_id": str(tash.id),
            "confirm_information": True,
            "match_score": by_code["TASH"]["match_score"],
            "match_rationale": by_code["TASH"]["factor_breakdown"],
        },
    )
    assert submit_res.status_code == 201
    referral = submit_res.json()
    ref_id = referral["id"]
    ref_code = referral["referral_code"]
    assert referral["status"] == "REFERRAL_SUBMITTED"
    assert len(referral["documents"]) == 2

    # Duplicate submission blocked with 409
    assert (
        api_client.post(
            "/api/v1/referrals/submit",
            headers=_auth(ref_token),
            json={"draft_id": draft_id, "destination_hospital_id": str(tash.id), "confirm_information": True},
        ).status_code
        == 409
    )

    # Unrelated hospital (DM-CSH) cannot see referral or download attached PDF
    assert api_client.get("/api/v1/referrals", headers=_auth(recv_dm_token)).json()["items"] == []
    assert api_client.get(f"/api/v1/referrals/{ref_id}", headers=_auth(recv_dm_token)).status_code == 403
    assert api_client.get(f"/api/v1/referrals/documents/{doc_v2['id']}/download", headers=_auth(recv_dm_token)).status_code == 403

    # TASH sees incoming referral, downloads PDF, marks under review, requests info, receives info, then REJECTS
    assert api_client.get(f"/api/v1/referrals/documents/{doc_v2['id']}/download", headers=_auth(recv_tash_token)).status_code == 200
    assert api_client.post(f"/api/v1/referrals/{ref_id}/mark-under-review", headers=_auth(recv_tash_token)).json()["status"] == "RECEIVING_HOSPITAL_REVIEW"
    assert api_client.post(
        f"/api/v1/referrals/{ref_id}/decision",
        headers=_auth(recv_tash_token),
        json={"decision": "ADDITIONAL_INFO_REQUESTED", "reason": "Provide latest troponin and ECG summary."},
    ).json()["status"] == "ADDITIONAL_INFO_REQUESTED"
    assert api_client.post(
        f"/api/v1/referrals/{ref_id}/provide-info",
        headers=_auth(ref_token),
        json={"response_note": "Troponin positive at 0.8 ng/mL; ECG shows anterior ST elevation."},
    ).json()["status"] == "RECEIVING_HOSPITAL_REVIEW"

    # Rejection without reason rejected (422)
    assert (
        api_client.post(
            f"/api/v1/referrals/{ref_id}/decision",
            headers=_auth(recv_tash_token),
            json={"decision": "REJECTED", "reason": "   "},
        ).status_code
        == 422
    )
    rej_res = api_client.post(
        f"/api/v1/referrals/{ref_id}/decision",
        headers=_auth(recv_tash_token),
        json={"decision": "REJECTED", "reason": "Cath lab undergoing emergency maintenance."},
    )
    assert rej_res.status_code == 200
    assert rej_res.json()["status"] == "REJECTED"

    # PHASE 11: Alternative hospital coordination -> FH-CSH verifies Cardiology capacity, reroute succeeds
    api_client.patch(
        f"/api/v1/hospitals/{fh.id}/resources/{fh_res.json()['id']}",
        headers=_auth(recv_fh_token),
        json={"total_capacity": 8, "available_capacity": 3, "availability_status": "AVAILABLE", "verify_now": True},
    )
    alt_res = api_client.get(f"/api/v1/referrals/{ref_id}/alternative-candidates", headers=_auth(ref_token))
    assert alt_res.status_code == 200
    assert str(tash.id) in alt_res.json()["excluded_hospital_ids"]

    reroute_res = api_client.post(
        f"/api/v1/referrals/{ref_id}/reroute",
        headers=_auth(ref_token),
        json={
            "new_destination_hospital_id": str(fh.id),
            "change_reason": "TASH cath lab unavailable; FH-CSH verified Cardiology capacity.",
            "confirm_reroute": True,
        },
    )
    assert reroute_res.status_code == 200
    rerouted = reroute_res.json()
    assert rerouted["status"] == "REFERRAL_SUBMITTED"
    assert len(rerouted["destination_attempts"]) == 2
    assert rerouted["destination_attempts"][0]["status"] == "REJECTED"
    assert rerouted["destination_attempts"][1]["status"] == "SUBMITTED"
    assert rerouted["destination_attempts"][1]["receiving_hospital_code"] == "FH-CSH"

    # Superseded hospital TASH loses active access once rerouted cleanly
    assert api_client.get(f"/api/v1/referrals/{ref_id}", headers=_auth(recv_tash_token)).status_code == 403

    # FH-CSH accepts referral cleanly
    acc_res = api_client.post(
        f"/api/v1/referrals/{ref_id}/decision",
        headers=_auth(recv_fh_token),
        json={"decision": "ACCEPTED", "reason": "Cardiology bed and interventional team confirmed."},
    )
    assert acc_res.status_code == 200
    assert acc_res.json()["status"] == "ACCEPTED"

    # PHASE 12: Appointments, Transfers, Handover, and Notifications (no PHI in alerts!)
    start_dt = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    end_dt = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()
    app_res = api_client.post(
        f"/api/v1/referrals/{ref_id}/appointments",
        headers=_auth(recv_fh_token),
        json={
            "scheduled_start": start_dt,
            "scheduled_end": end_dt,
            "location_details": "Cardiac ICU Ward B, 2nd Floor",
            "attending_clinician": "Dr. Selamawit Tadesse",
            "confirm_immediately": True,
        },
    )
    assert app_res.status_code == 201
    assert app_res.json()["status"] == "CONFIRMED"
    assert api_client.get(f"/api/v1/referrals/{ref_id}", headers=_auth(ref_token)).json()["status"] == "APPOINTMENT_CONFIRMED"

    tr_res = api_client.post(
        f"/api/v1/referrals/{ref_id}/transfers",
        headers=_auth(ref_token),
        json={"transport_mode": "ALS Ambulance", "escort_details": "Critical Care Nurse + Paramedic"},
    )
    assert tr_res.status_code == 201
    tr_id = tr_res.json()["id"]
    assert tr_res.json()["status"] == "PLANNED"

    assert (
        api_client.patch(
            f"/api/v1/referrals/{ref_id}/transfers/{tr_id}",
            headers=_auth(ref_token),
            json={"status": "DISPATCHED"},
        ).json()["status"]
        == "DISPATCHED"
    )
    # Invalid jump DISPATCHED -> ARRIVED fails if done by referring liaison (only receiving confirms arrival/handover)
    assert (
        api_client.patch(
            f"/api/v1/referrals/{ref_id}/transfers/{tr_id}",
            headers=_auth(ref_token),
            json={"status": "ARRIVED"},
        ).status_code
        == 403
    )
    assert (
        api_client.patch(
            f"/api/v1/referrals/{ref_id}/transfers/{tr_id}",
            headers=_auth(recv_fh_token),
            json={"status": "ARRIVED", "handover_notes": "Patient arrived safely in ED bay 4."},
        ).json()["status"]
        == "ARRIVED"
    )
    done_tr = api_client.patch(
        f"/api/v1/referrals/{ref_id}/transfers/{tr_id}",
        headers=_auth(recv_fh_token),
        json={"status": "HANDOVER_COMPLETE", "handover_notes": "Bedside handover accepted by ICU resident."},
    )
    assert done_tr.status_code == 200
    assert done_tr.json()["status"] == "HANDOVER_COMPLETE"

    final_ref = api_client.get(f"/api/v1/referrals/{ref_id}", headers=_auth(ref_token)).json()
    assert final_ref["status"] == "COMPLETED"
    assert final_ref["completed_at"] is not None

    # Notifications & channel readiness verification (no PHI in notification previews!)
    ref_notifs = api_client.get("/api/v1/notifications", headers=_auth(ref_token)).json()
    assert ref_notifs["unread_count"] >= 4
    channels = {c["channel"]: c for c in ref_notifs["channels"]}
    assert channels["in_app"]["delivered"] is True
    assert channels["ethio_telecom_sms"]["status"] == "disabled"
    for item in ref_notifs["items"]:
        assert ref_code in item["title"] or ref_code in item["message"]
        assert "Abebe Bikila" not in item["title"] and "Abebe Bikila" not in item["message"]
        assert "+251911000111" not in item["message"]

    # Cross-hospital notification mark-read blocked (403)
    first_notif_id = ref_notifs["items"][0]["id"]
    assert api_client.patch(f"/api/v1/notifications/{first_notif_id}/read", headers=_auth(recv_dm_token)).status_code == 403
    assert api_client.patch(f"/api/v1/notifications/{first_notif_id}/read", headers=_auth(ref_token)).json()["is_read"] is True
    assert api_client.post("/api/v1/notifications/read-all", headers=_auth(ref_token)).json()["updated_count"] >= 1
