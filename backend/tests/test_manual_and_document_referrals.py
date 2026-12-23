"""Comprehensive tests for AI-optional manual referral workflow and optional clinical document extraction."""

import base64
import json
import uuid
import zlib

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.endpoints.ai_conversations import get_optional_ai_provider
from app.core.config import Settings, get_settings
from app.db.seed import seed_hospitals
from app.db.session import dispose_engine, init_engine
from app.main import app
from app.models import (
    AuditLog,
    Hospital,
    Notification,
    Referral,
    ReferralDraft,
    ReferralStatus,
)
from app.services.ai.base import (
    AIProviderClient,
    AICompletionRequest,
    AICompletionResponse,
    AIStructuredCompletionRequest,
    AIStructuredCompletionResponse,
    AITokenUsage,
)
from app.services.manual_referral_service import extract_text_from_uploaded_document
from app.services.user_service import create_initial_super_admin

TEST_JWT_SECRET = "test-only-referrix-manual-workflow-secret-32"


class _FakeDocumentAIProvider(AIProviderClient):
    provider_name = "openai"
    model_name = "gpt-4o-mini"

    def generate_chat_completion(self, request: AICompletionRequest) -> AICompletionResponse:
        return AICompletionResponse(
            content="OK",
            provider_name=self.provider_name,
            model_name=self.model_name,
            finish_reason="stop",
        )

    def generate_structured_completion(
        self,
        request: AIStructuredCompletionRequest,
    ) -> AIStructuredCompletionResponse:
        payload = {
            "document_summary": "Tigist Alemu, 52-year-old female referred from UOG-CSH with acute severe dyspnea requiring Cardiology ICU.",
            "patient_identification": {
                "patient_full_name": {"value": "Tigist Alemu", "certainty": "HIGH"},
                "age": {"value": "52 years", "certainty": "HIGH"},
                "sex": {"value": "FEMALE", "certainty": "HIGH"},
                "address": {"value": "Gondar, Amhara", "certainty": "MEDIUM"},
            },
            "clinical_presentation": {
                "chief_complaint": {"value": "Acute severe dyspnea and chest tightness", "certainty": "HIGH"},
                "presenting_symptoms": {"value": ["dyspnea", "orthopnea"], "certainty": "HIGH"},
                "examination_findings": {"value": "Bilateral basal crackles, JVP elevated", "certainty": "HIGH"},
                "working_diagnosis": {
                    "value": "Decompensated heart failure (clinician note)",
                    "certainty": "MEDIUM",
                    "needs_verification": True,
                },
            },
            "vital_signs": {
                "blood_pressure": {
                    "value": {"value": "155/95", "unit": "mmHg", "original_text": "BP 155/95"},
                    "certainty": "HIGH",
                },
                "oxygen_saturation": {
                    "value": {"value": "90", "unit": "%", "original_text": "SpO2 90%"},
                    "certainty": "HIGH",
                },
            },
            "investigations_and_treatment": {
                "known_allergies": {"value": ["Penicillin"], "certainty": "HIGH"},
                "treatment_already_provided": {"value": "IV Furosemide 40 mg stat", "certainty": "HIGH"},
            },
            "referral_details": {
                "referring_clinician": {"value": "Dr. Mekonnen Hailu", "certainty": "HIGH"},
                "referral_reason": {"value": "Requires Cardiology ICU monitoring and echocardiography.", "certainty": "HIGH"},
                "requested_specialty": {"value": "Cardiology", "certainty": "HIGH"},
                "required_equipment": {"value": ["Cardiac ICU Beds"], "certainty": "HIGH"},
                "urgency_level": {"value": "URGENT", "certainty": "HIGH"},
            },
        }
        return AIStructuredCompletionResponse(
            parsed_payload=payload,
            provider_name=self.provider_name,
            model_name=self.model_name,
            finish_reason="stop",
            usage=AITokenUsage(prompt_tokens=200, completion_tokens=160, total_tokens=360),
            structured_mode="json_schema",
        )


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _login(api_client: TestClient, email: str, password: str) -> str:
    resp = api_client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _build_minimal_pdf(text_line: str) -> bytes:
    stream_body = f"BT /F1 12 Tf 72 720 Td ({text_line}) Tj ET".encode("latin-1")
    compressed = zlib.compress(stream_body)
    return (
        b"%PDF-1.4\n"
        b"1 0 obj << /Length "
        + str(len(compressed)).encode("ascii")
        + b" /Filter /FlateDecode >> stream\n"
        + compressed
        + b"\nendstream endobj\n%%EOF"
    )


@pytest.fixture()
def no_ai_client(
    test_database_url: str,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> TestClient:
    """FastAPI TestClient configured with ZERO AI keys so AI/chatbot is completely disabled."""
    dispose_engine()
    settings = Settings(
        _env_file=None,
        DATABASE_URL=test_database_url,
        TEST_DATABASE_URL=test_database_url,
        JWT_SECRET_KEY=TEST_JWT_SECRET,
        JWT_ALGORITHM="HS256",
        ACCESS_TOKEN_EXPIRE_MINUTES=30,
        OPENAI_API_KEY=None,
        AI_API_KEY=None,
        AI_EXTRACTION_API_KEY=None,
        STORAGE_ROOT=str(tmp_path / "manual_storage"),
    )
    get_settings.cache_clear()
    for target in (
        "app.core.config.get_settings",
        "app.core.security.get_settings",
        "app.services.auth_service.get_settings",
        "app.db.session.get_settings",
        "app.api.v1.endpoints.auth.get_settings",
        "app.api.v1.endpoints.ai_conversations.get_settings",
        "app.api.v1.endpoints.referral_documents.get_settings",
        "app.api.v1.endpoints.referrals.get_settings",
        "app.api.v1.endpoints.coordination.get_settings",
        "app.api.v1.endpoints.notifications.get_settings",
        "app.services.extraction_service.get_settings",
        "app.services.ai_conversation_service.get_settings",
        "app.services.manual_referral_service.get_settings",
    ):
        monkeypatch.setattr(target, lambda: settings)

    init_engine(settings)
    app.dependency_overrides.pop(get_optional_ai_provider, None)
    yield TestClient(app)


def _setup_hospitals_and_users(api_client: TestClient, db_session: Session):
    seed_hospitals(db_session)
    create_initial_super_admin(
        db_session,
        email="super.manual@referrix-health.org",
        full_name="Manual Workflow Admin",
        password="SuperAdminPass!2026",
    )
    db_session.commit()

    admin_token = _login(api_client, "super.manual@referrix-health.org", "SuperAdminPass!2026")
    hospitals = {h.code: h for h in db_session.scalars(select(Hospital)).all()}
    uog = hospitals["UOG-CSH"]
    tash = hospitals["TASH"]
    fh = hospitals["FH-CSH"]

    card_resp = api_client.post(
        "/api/v1/admin/specialties",
        headers=_auth(admin_token),
        json={"code": "CARD-MAN", "name": "Cardiology", "category": "Internal Medicine"},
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

    ref_token = create_liaison("manual.ref.uog@referrix.org", "UOG Manual Liaison", "REFERRING_LIAISON", uog.id)
    recv_tash_token = create_liaison("manual.recv.tash@referrix.org", "TASH Receiving", "RECEIVING_LIAISON", tash.id)
    other_ref_token = create_liaison("manual.ref.fh@referrix.org", "FH Other Referring", "REFERRING_LIAISON", fh.id)

    res_create = api_client.post(
        f"/api/v1/hospitals/{tash.id}/resources",
        headers=_auth(recv_tash_token),
        json={
            "department_id": tash_dept_id,
            "specialty_id": card_id,
            "resource_type": "ICU_BED",
            "name": "Cardiac ICU Beds",
            "total_capacity": 10,
            "available_capacity": 3,
            "unit": "beds",
            "availability_status": "AVAILABLE",
            "verify_now": True,
        },
    )
    assert res_create.status_code == 201

    return admin_token, hospitals, ref_token, recv_tash_token, other_ref_token


def test_complete_manual_referral_without_ai_and_chatbot_failure_isolation(
    no_ai_client: TestClient,
    db_session: Session,
) -> None:
    """Manual referral workflow works completely even when AI/chatbot has no API key and returns 503."""
    admin_token, hospitals, ref_token, recv_tash_token, other_ref_token = _setup_hospitals_and_users(
        no_ai_client, db_session
    )
    uog = hospitals["UOG-CSH"]
    tash = hospitals["TASH"]
    fh = hospitals["FH-CSH"]

    # Confirm chatbot itself fails cleanly with 503 because no API key is configured
    conv_resp = no_ai_client.post(
        "/api/v1/ai/conversations",
        headers=_auth(ref_token),
        json={"title": "Optional Chatbot Check"},
    )
    assert conv_resp.status_code == 201
    conv_id = conv_resp.json()["id"]
    msg_fail = no_ai_client.post(
        f"/api/v1/ai/conversations/{conv_id}/messages",
        headers=_auth(ref_token),
        json={"content": "Should fail gracefully without key"},
    )
    assert msg_fail.status_code == 503

    # Specialties catalog endpoint accessible cleanly to hospital liaisons
    specs_resp = no_ai_client.get("/api/v1/referrals/specialties", headers=_auth(ref_token))
    assert specs_resp.status_code == 200
    assert any(s["name"] == "Cardiology" for s in specs_resp.json())

    # Security: unauthenticated -> 401; Super Admin -> 403; hospital spoofing -> 403;
    # dual-capability liaison (recv_tash_token) may initiate manual drafts at their own hospital (TASH)
    assert no_ai_client.post("/api/v1/referrals/manual-drafts", json={}).status_code == 401
    assert (
        no_ai_client.post(
            "/api/v1/referrals/manual-drafts",
            headers=_auth(admin_token),
            json={},
        ).status_code
        == 403
    )
    recv_own_draft = no_ai_client.post(
        "/api/v1/referrals/manual-drafts",
        headers=_auth(recv_tash_token),
        json={"chief_complaint": "Outgoing case initiated by dual-capability liaison"},
    )
    assert recv_own_draft.status_code == 201
    assert recv_own_draft.json()["referring_hospital"]["id"] == str(tash.id)
    assert (
        no_ai_client.post(
            "/api/v1/referrals/manual-drafts",
            headers=_auth(ref_token),
            json={"hospital_id": str(fh.id), "chief_complaint": "Spoof attempt"},
        ).status_code
        == 403
    )

    # Create manual draft WITHOUT AI (saving partial draft first, then updating)
    draft_create = no_ai_client.post(
        "/api/v1/referrals/manual-drafts",
        headers=_auth(ref_token),
        json={
            "patient_full_name": "Solomon Girma",
            "patient_id": "MRN-UOG-774",
            "age": "58 years",
            "sex": "MALE",
            "phone_number": "+251911223344",
            "address": "Gondar, Kebele 05",
            "chief_complaint": "Acute crushing chest pain",
            "presenting_symptoms": ["chest pain", "diaphoresis"],
            "relevant_medical_history": ["Hypertension"],
            "examination_findings": "Diaphoretic, S3 gallop",
            "blood_pressure": "165/95",
            "heart_rate": "104 bpm",
            "oxygen_saturation": "93%",
            "working_diagnosis": "Suspected Acute Coronary Syndrome",
            "requested_specialty": "Cardiology",
            "required_procedures": ["Cardiac catheterization"],
            "required_equipment": ["Cardiac ICU Beds", "Ventilator"],
            "urgency_level": "URGENT",
            "clinical_observations": "Stabilized on oxygen 4L/min",
            "referring_clinician": "Dr. Dawit Tadesse",
            "referral_reason": "Requires urgent Cardiology catheterization and ICU monitoring.",
            "relevant_clinical_context": "Ambulance escort arranged.",
        },
    )
    assert draft_create.status_code == 201, draft_create.text
    draft = draft_create.json()
    draft_id = draft["id"]
    assert draft["conversation_id"] is None
    assert draft["referring_hospital_id"] == str(uog.id)
    assert draft["structured_data"]["clinical_presentation"]["working_diagnosis"]["value"] == (
        "Suspected Acute Coronary Syndrome"
    )
    assert draft["structured_data"]["referral_details"]["referring_clinician"]["value"] == (
        "Dr. Dawit Tadesse"
    )

    # Other hospital liaison cannot modify someone else's manual draft
    assert (
        no_ai_client.patch(
            f"/api/v1/referrals/manual-drafts/{draft_id}",
            headers=_auth(other_ref_token),
            json={"chief_complaint": "Tamper"},
        ).status_code
        == 403
    )

    # Save Draft edit works without AI
    draft_patch = no_ai_client.patch(
        f"/api/v1/referrals/manual-drafts/{draft_id}",
        headers=_auth(ref_token),
        json={"heart_rate": "98 bpm"},
    )
    assert draft_patch.status_code == 200
    assert draft_patch.json()["structured_data"]["vital_signs"]["heart_rate"]["value"]["value"] == "98"

    # Find Suitable Hospitals using registered DB capabilities (Cardiology + Cardiac ICU Beds)
    match_resp = no_ai_client.post(
        "/api/v1/matching/hospitals",
        headers=_auth(ref_token),
        json={"draft_id": draft_id, "include_unsuitable": True},
    )
    assert match_resp.status_code == 200, match_resp.text
    candidates = match_resp.json()["candidates"]
    tash_cand = next(c for c in candidates if c["hospital"]["id"] == str(tash.id))
    assert tash_cand["availability_tier"] == "RECOMMENDED_VERIFIED"
    assert any("Cardiac ICU Beds" in r for r in tash_cand["match_reasons"])
    assert any("Ventilator" in m for m in tash_cand["missing_information"])

    # Confirm selected destination
    sel_resp = no_ai_client.post(
        f"/api/v1/referrals/drafts/{draft_id}/select-destination",
        headers=_auth(ref_token),
        json={"destination_hospital_id": str(tash.id)},
    )
    assert sel_resp.status_code == 200

    # Generate A4 PDF packet from manual draft without AI
    pdf_resp = no_ai_client.post(
        f"/api/v1/referrals/drafts/{draft_id}/documents",
        headers=_auth(ref_token),
        json={},
    )
    assert pdf_resp.status_code == 201, pdf_resp.text

    # Submit referral formally
    submit_resp = no_ai_client.post(
        "/api/v1/referrals/submit",
        headers=_auth(ref_token),
        json={
            "draft_id": draft_id,
            "destination_hospital_id": str(tash.id),
            "confirm_information": True,
            "match_score": tash_cand["match_score"],
            "submission_notes": "Patient ready for transfer once accepted.",
        },
    )
    assert submit_resp.status_code == 201, submit_resp.text
    submitted = submit_resp.json()
    referral_id = submitted["id"]
    assert submitted["referral_code"].startswith("REF-")
    assert submitted["status"] == ReferralStatus.REFERRAL_SUBMITTED.value
    assert submitted["referring_hospital"]["id"] == str(uog.id)
    assert submitted["current_receiving_hospital"]["id"] == str(tash.id)

    # Cannot edit manual draft after formal submission
    assert (
        no_ai_client.patch(
            f"/api/v1/referrals/manual-drafts/{draft_id}",
            headers=_auth(ref_token),
            json={"chief_complaint": "Post-submit tamper"},
        ).status_code
        == 409
    )

    # Verify Receiving Liaison sees incoming referral, marks under review, and accepts
    recv_list = no_ai_client.get("/api/v1/referrals", headers=_auth(recv_tash_token))
    assert recv_list.status_code == 200
    assert any(item["id"] == referral_id for item in recv_list.json()["items"])

    ref_list = no_ai_client.get("/api/v1/referrals", headers=_auth(ref_token))
    assert ref_list.status_code == 200
    assert any(item["id"] == referral_id for item in ref_list.json()["items"])

    # Dashboard stats show outgoing/incoming referral cleanly
    assert (
        no_ai_client.get("/api/v1/liaison/dashboard/referring", headers=_auth(ref_token)).json()["stats"]["total_referrals"]
        == 1
    )
    assert (
        no_ai_client.get("/api/v1/liaison/dashboard/receiving", headers=_auth(recv_tash_token)).json()["stats"]["total_incoming_referrals"]
        == 1
    )

    # Receiving liaison reviews and accepts
    assert (
        no_ai_client.post(
            f"/api/v1/referrals/{referral_id}/mark-under-review",
            headers=_auth(recv_tash_token),
        ).status_code
        == 200
    )
    accept_resp = no_ai_client.post(
        f"/api/v1/referrals/{referral_id}/decision",
        headers=_auth(recv_tash_token),
        json={"decision": "ACCEPTED", "reason": "Cardiac ICU bed allocated."},
    )
    assert accept_resp.status_code == 200
    assert accept_resp.json()["status"] == ReferralStatus.ACCEPTED.value

    # Audit log & notification created
    audit = db_session.scalar(
        select(AuditLog).where(AuditLog.action == "MANUAL_REFERRAL_DRAFT_CREATED")
    )
    assert audit is not None
    notif = db_session.scalar(
        select(Notification).where(Notification.referral_id == uuid.UUID(referral_id))
    )
    assert notif is not None


def test_optional_document_upload_extraction_review_edit_and_pdf_parser(
    no_ai_client: TestClient,
    db_session: Session,
) -> None:
    """Optional document extraction populates form for review/edit; missing AI fails gracefully without blocking manual submission."""
    _, hospitals, ref_token, recv_tash_token, _ = _setup_hospitals_and_users(no_ai_client, db_session)
    tash = hospitals["TASH"]

    # Pure-Python PDF text extractor test
    pdf_bytes = _build_minimal_pdf("Patient Tigist Alemu 52y F BP 155/95 SpO2 90 Cardiology")
    parsed_pdf_text = extract_text_from_uploaded_document(
        filename="referral_note.pdf",
        mime_type="application/pdf",
        content_base64=base64.b64encode(pdf_bytes).decode("ascii"),
    )
    assert "Tigist Alemu" in parsed_pdf_text
    assert "Cardiology" in parsed_pdf_text

    doc_text = (
        "Referral Note from Dr. Mekonnen Hailu\n"
        "Patient: Tigist Alemu, Age 52 years, Sex: Female, Address: Gondar, Amhara.\n"
        "Chief Complaint: Acute severe dyspnea and chest tightness.\n"
        "BP 155/95 mmHg, SpO2 90%.\n"
        "Preliminary diagnosis: Decompensated heart failure.\n"
        "Reason: Requires Cardiology ICU monitoring and echocardiography.\n"
    )
    doc_b64 = base64.b64encode(doc_text.encode("utf-8")).decode("ascii")

    # Without AI configured, optional extract-document returns 503 without creating corrupt drafts
    fail_extract = no_ai_client.post(
        "/api/v1/referrals/extract-document",
        headers=_auth(ref_token),
        json={"filename": "letter.txt", "mime_type": "text/plain", "content_base64": doc_b64},
    )
    assert fail_extract.status_code == 503
    assert db_session.query(ReferralDraft).count() == 0

    # With optional AI provider enabled, extraction populates draft + recommends hospitals + flags clinician diagnosis for verification
    app.dependency_overrides[get_optional_ai_provider] = lambda: _FakeDocumentAIProvider()
    try:
        ok_extract = no_ai_client.post(
            "/api/v1/referrals/extract-document",
            headers=_auth(ref_token),
            json={"filename": "letter.txt", "mime_type": "text/plain", "content_base64": doc_b64},
        )
    finally:
        app.dependency_overrides.pop(get_optional_ai_provider, None)

    assert ok_extract.status_code == 200, ok_extract.text
    res_body = ok_extract.json()
    draft = res_body["draft"]
    draft_id = draft["id"]
    assert draft["conversation_id"] is None
    assert "Tigist Alemu" in res_body["extracted_summary"]
    assert res_body["ai_model_used"] == "gpt-4o-mini"
    assert draft["structured_data"]["clinical_presentation"]["working_diagnosis"]["verification_status"] == (
        "NEEDS_VERIFICATION"
    )
    assert len(res_body["missing_fields"]) > 0
    assert res_body["recommended_hospitals"] is not None
    assert any(
        c["hospital"]["id"] == str(tash.id)
        for c in res_body["recommended_hospitals"]["candidates"]
    )

    # Liaison reviews & edits extracted details manually (with NO AI active!)
    edited = no_ai_client.patch(
        f"/api/v1/referrals/manual-drafts/{draft_id}",
        headers=_auth(ref_token),
        json={
            "working_diagnosis": "Acute Decompensated Heart Failure (confirmed by clinician)",
            "phone_number": "+251911887766",
        },
    )
    assert edited.status_code == 200
    edited_data = edited.json()
    assert edited_data["structured_data"]["clinical_presentation"]["working_diagnosis"]["verification_status"] in {
        "HUMAN_VERIFIED",
        "HUMAN_CORRECTED",
    }

    # Select destination & submit without AI
    assert (
        no_ai_client.post(
            f"/api/v1/referrals/drafts/{draft_id}/select-destination",
            headers=_auth(ref_token),
            json={"destination_hospital_id": str(tash.id)},
        ).status_code
        == 200
    )
    sub = no_ai_client.post(
        "/api/v1/referrals/submit",
        headers=_auth(ref_token),
        json={
            "draft_id": draft_id,
            "destination_hospital_id": str(tash.id),
            "confirm_information": True,
        },
    )
    assert sub.status_code == 201
    assert (
        no_ai_client.get("/api/v1/referrals", headers=_auth(recv_tash_token)).json()["total"]
        == 1
    )


def test_manual_and_document_error_handling_and_required_fields(
    no_ai_client: TestClient,
    db_session: Session,
) -> None:
    """Validate invalid clinical inputs, unsupported/corrupt uploads, and missing required submission fields."""
    _, hospitals, ref_token, _, _ = _setup_hospitals_and_users(no_ai_client, db_session)
    tash = hospitals["TASH"]

    # Invalid vital sign / sex / DOB -> 422
    assert (
        no_ai_client.post(
            "/api/v1/referrals/manual-drafts",
            headers=_auth(ref_token),
            json={"chief_complaint": "Chest pain", "blood_pressure": "invalid-bp"},
        ).status_code
        == 422
    )
    assert (
        no_ai_client.post(
            "/api/v1/referrals/manual-drafts",
            headers=_auth(ref_token),
            json={"chief_complaint": "Chest pain", "sex": "INVALID_SEX"},
        ).status_code
        == 422
    )
    assert (
        no_ai_client.post(
            "/api/v1/referrals/manual-drafts",
            headers=_auth(ref_token),
            json={"chief_complaint": "Chest pain", "date_of_birth": "2099-01-01"},
        ).status_code
        == 422
    )

    # Unsupported file extension, invalid base64, and corrupt docx -> 422
    assert (
        no_ai_client.post(
            "/api/v1/referrals/extract-document",
            headers=_auth(ref_token),
            json={
                "filename": "malware.exe",
                "content_base64": base64.b64encode(b"MZ...").decode("ascii"),
            },
        ).status_code
        == 422
    )
    assert (
        no_ai_client.post(
            "/api/v1/referrals/extract-document",
            headers=_auth(ref_token),
            json={"filename": "notes.txt", "content_base64": "not-valid-base64!!!"},
        ).status_code
        == 422
    )
    assert (
        no_ai_client.post(
            "/api/v1/referrals/extract-document",
            headers=_auth(ref_token),
            json={
                "filename": "broken.docx",
                "content_base64": base64.b64encode(b"not-a-zip").decode("ascii"),
            },
        ).status_code
        == 422
    )

    # Save partial manual draft (allowed cleanly) -> submitting without required fields must return 422
    partial = no_ai_client.post(
        "/api/v1/referrals/manual-drafts",
        headers=_auth(ref_token),
        json={"chief_complaint": "Shortness of breath"},
    )
    assert partial.status_code == 201
    draft_id = partial.json()["id"]

    incomplete_submit = no_ai_client.post(
        "/api/v1/referrals/submit",
        headers=_auth(ref_token),
        json={
            "draft_id": draft_id,
            "destination_hospital_id": str(tash.id),
            "confirm_information": True,
        },
    )
    assert incomplete_submit.status_code == 422
    assert "Patient full name" in incomplete_submit.json()["detail"]
    assert "Referral reason" in incomplete_submit.json()["detail"]
