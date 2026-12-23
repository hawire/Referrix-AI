"""Phase 7 tests for structured referral extraction, vital/enum validation, draft ownership, and safety."""

from datetime import datetime, timezone
import json
import uuid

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
    DraftExtractionStatus,
    Hospital,
    Referral,
    ReferralDraft,
    Specialty,
)
from app.schemas.extraction import RawAIExtractionEnvelope
from app.services.ai.base import (
    AIChatTurn,
    AICompletionRequest,
    AICompletionResponse,
    AINotConfiguredError,
    AIProviderAuthenticationError,
    AIProviderClient,
    AIProviderContextLimitError,
    AIProviderModelError,
    AIProviderQuotaError,
    AIProviderRateLimitError,
    AIProviderResponseError,
    AIProviderTimeoutError,
    AIProviderUpstreamError,
    AIStructuredCompletionRequest,
    AIStructuredCompletionResponse,
    AITokenUsage,
    sanitize_provider_error_text,
)
from app.services.ai.factory import (
    create_extraction_provider,
    get_extraction_provider_status,
)
from app.services.ai.gemini_provider import GeminiProvider
from app.services.ai.openai_provider import OpenAIChatProvider
from app.services.user_service import create_initial_super_admin

TEST_JWT_SECRET = "test-only-referrix-jwt-secret-key-minimum-32-chars"


class FakeStructuredAIProvider(AIProviderClient):
    """Programmable AI provider test double supporting chat and structured extraction."""

    def __init__(self) -> None:
        self.provider_name = "gemini"
        self.model_name = "gpt-4o-mini"
        self.chat_reply = "Noted. Thank you for sharing the patient referral summary."
        self.structured_payload_queue: list[dict | Exception] = []
        self.captured_requests: list[AIStructuredCompletionRequest] = []

    def generate_chat_completion(self, request: AICompletionRequest) -> AICompletionResponse:
        return AICompletionResponse(
            content=self.chat_reply,
            provider_name=self.provider_name,
            model_name=self.model_name,
            finish_reason="stop",
            usage=AITokenUsage(prompt_tokens=60, completion_tokens=20, total_tokens=80),
        )

    def generate_structured_completion(
        self,
        request: AIStructuredCompletionRequest,
    ) -> AIStructuredCompletionResponse:
        self.captured_requests.append(request)
        if not self.structured_payload_queue:
            raise AssertionError("FakeStructuredAIProvider queue exhausted unexpectedly.")
        nxt = self.structured_payload_queue.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return AIStructuredCompletionResponse(
            parsed_payload=nxt,
            provider_name=self.provider_name,
            model_name=self.model_name,
            finish_reason="stop",
            usage=AITokenUsage(prompt_tokens=180, completion_tokens=220, total_tokens=400),
            structured_mode="json_schema",
        )


def _apply_settings(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> None:
    get_settings.cache_clear()
    monkeypatch.setattr("app.core.config.get_settings", lambda: settings)
    monkeypatch.setattr("app.core.security.get_settings", lambda: settings)
    monkeypatch.setattr("app.services.auth_service.get_settings", lambda: settings)
    monkeypatch.setattr("app.db.session.get_settings", lambda: settings)
    monkeypatch.setattr("app.api.v1.endpoints.health.get_settings", lambda: settings)
    monkeypatch.setattr("app.api.v1.endpoints.ai_conversations.get_settings", lambda: settings)
    monkeypatch.setattr("app.api.v1.endpoints.ai_extraction.get_settings", lambda: settings)
    monkeypatch.setattr("app.services.ai_conversation_service.get_settings", lambda: settings)
    monkeypatch.setattr("app.services.extraction_service.get_settings", lambda: settings)


@pytest.fixture()
def api_client(
    test_database_url: str,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> TestClient:
    """Provide FastAPI TestClient wired to isolated test PostgreSQL DB."""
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
    )
    _apply_settings(monkeypatch, settings)
    init_engine(settings)
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_optional_ai_provider, None)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _login(api_client: TestClient, email: str, password: str) -> str:
    resp = api_client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _bootstrap_network(
    api_client: TestClient,
    db_session: Session,
) -> tuple[str, dict[str, Hospital], Specialty]:
    seed_hospitals(db_session)
    cardiology = Specialty(
        code="CARD",
        name="Cardiology",
        category="Internal Medicine",
        is_active=True,
    )
    db_session.add(cardiology)
    create_initial_super_admin(
        db_session,
        email="phase7.admin@referrix-health.org",
        full_name="Phase 7 Super Admin",
        password="AdminStrongPass!2026",
    )
    db_session.commit()
    token = _login(api_client, "phase7.admin@referrix-health.org", "AdminStrongPass!2026")
    hospitals = {
        h.code: h
        for h in db_session.scalars(select(Hospital).order_by(Hospital.code.asc())).all()
    }
    return token, hospitals, cardiology


def _create_liaison(
    api_client: TestClient,
    admin_token: str,
    *,
    email: str,
    full_name: str,
    role: str,
    hospital_id: uuid.UUID,
) -> tuple[str, str]:
    resp = api_client.post(
        "/api/v1/admin/users",
        headers=_auth(admin_token),
        json={
            "email": email,
            "full_name": full_name,
            "password": "LiaisonPass!2026",
            "role": role,
            "primary_hospital_id": str(hospital_id),
        },
    )
    assert resp.status_code == 201, resp.text
    token = _login(api_client, email, "LiaisonPass!2026")
    return resp.json()["id"], token


def _prompt_extraction_payload() -> dict:
    """Return realistic partial extraction matching the Phase 7 example clinical note."""
    return {
        "patient_identification": {
            "age": {
                "value": "45 years",
                "source_message_sequences": [1],
                "source_quote": "45-year-old male patient",
                "certainty": "HIGH",
            },
            "sex": {
                "value": "male",
                "source_message_sequences": [1],
                "source_quote": "45-year-old male patient",
                "certainty": "HIGH",
            },
        },
        "clinical_presentation": {
            "chief_complaint": {
                "value": "Chest pain and shortness of breath",
                "source_message_sequences": [1],
                "source_quote": "experiencing chest pain and shortness of breath for two days",
                "certainty": "HIGH",
            },
            "presenting_symptoms": {
                "value": ["chest pain", "shortness of breath"],
                "source_message_sequences": [1],
                "certainty": "HIGH",
            },
            "symptom_duration": {
                "value": "2 days",
                "source_message_sequences": [1],
                "source_quote": "for two days",
                "certainty": "HIGH",
            },
        },
        "vital_signs": {
            "blood_pressure": {
                "value": {"value": "150/95", "unit": "mmHg", "original_text": "150/95"},
                "source_message_sequences": [1],
                "source_quote": "blood pressure is 150/95",
                "certainty": "HIGH",
            }
        },
        "investigations_and_treatment": {},
        "referral_details": {
            "referral_reason": {
                "value": "Requires cardiology evaluation unavailable at referring hospital",
                "source_message_sequences": [1],
                "source_quote": "our hospital does not have the necessary specialist",
                "certainty": "HIGH",
            },
            "requested_specialty": {
                "value": "Cardiology",
                "source_message_sequences": [1],
                "source_quote": "need a cardiology evaluation",
                "certainty": "HIGH",
            },
            "urgency_level": {
                "value": "URGENT",
                "source_message_sequences": [1],
                "certainty": "MEDIUM",
                "needs_verification": True,
            },
        },
    }


def _complete_extraction_payload(dest_hospital_id: str) -> dict:
    return {
        "patient_identification": {
            "patient_full_name": {"value": "Abebe Kebede", "source_message_sequences": [1], "certainty": "HIGH"},
            "patient_id": {"value": "PAT-ETH-7741", "source_message_sequences": [1], "certainty": "HIGH"},
            "age": {"value": "58 years", "source_message_sequences": [1], "certainty": "HIGH"},
            "date_of_birth": {"value": "1968-03-14", "source_message_sequences": [1], "certainty": "HIGH"},
            "sex": {"value": "MALE", "source_message_sequences": [1], "certainty": "HIGH"},
            "phone_number": {"value": "+251911223344", "source_message_sequences": [1], "certainty": "HIGH"},
            "address": {"value": "Addis Ababa, Kirkos", "source_message_sequences": [1], "certainty": "HIGH"},
        },
        "clinical_presentation": {
            "chief_complaint": {"value": "Acute substernal chest tightness", "source_message_sequences": [1], "certainty": "HIGH"},
            "presenting_symptoms": {"value": ["chest tightness", "diaphoresis"], "source_message_sequences": [1], "certainty": "HIGH"},
            "symptom_duration": {"value": "6 hours", "source_message_sequences": [1], "certainty": "HIGH"},
            "symptom_onset": {"value": "Acute onset at rest", "source_message_sequences": [1], "certainty": "HIGH"},
            "relevant_medical_history": {"value": ["hypertension"], "source_message_sequences": [1], "certainty": "HIGH"},
            "relevant_surgical_history": {"value": ["appendectomy (2012)"], "source_message_sequences": [1], "certainty": "HIGH"},
            "examination_findings": {"value": "Bibasilar crackles on auscultation", "source_message_sequences": [1], "certainty": "HIGH"},
            "clinical_observations": {"value": "Alert and oriented, mild respiratory distress", "source_message_sequences": [1], "certainty": "HIGH"},
        },
        "vital_signs": {
            "blood_pressure": {"value": {"value": "165/98", "unit": "mmHg", "original_text": "BP 165/98 mmHg"}, "source_message_sequences": [1], "certainty": "HIGH"},
            "heart_rate": {"value": {"value": "108", "unit": "bpm", "original_text": "HR 108 bpm"}, "source_message_sequences": [1], "certainty": "HIGH"},
            "respiratory_rate": {"value": {"value": "24", "unit": "breaths/min", "original_text": "RR 24"}, "source_message_sequences": [1], "certainty": "HIGH"},
            "temperature": {"value": {"value": "37.1", "unit": "C", "original_text": "37.1 C"}, "source_message_sequences": [1], "certainty": "HIGH"},
            "oxygen_saturation": {"value": {"value": "91", "unit": "%", "original_text": "SpO2 91%"}, "source_message_sequences": [1], "certainty": "HIGH"},
            "weight": {"value": {"value": "76", "unit": "kg", "original_text": "76 kg"}, "source_message_sequences": [1], "certainty": "HIGH"},
            "height": {"value": {"value": "173", "unit": "cm", "original_text": "173 cm"}, "source_message_sequences": [1], "certainty": "HIGH"},
        },
        "investigations_and_treatment": {
            "laboratory_results": {"value": ["Troponin I elevated"], "source_message_sequences": [1], "certainty": "HIGH"},
            "imaging_results": {"value": ["12-lead ECG ST elevation V2-V4"], "source_message_sequences": [1], "certainty": "HIGH"},
            "other_investigations": {"value": ["Bedside echo pending"], "source_message_sequences": [1], "certainty": "HIGH"},
            "current_medications": {"value": ["amlodipine 5mg daily"], "source_message_sequences": [1], "certainty": "HIGH"},
            "known_allergies": {"value": ["No known drug allergies"], "source_message_sequences": [1], "certainty": "HIGH"},
            "treatment_already_provided": {"value": "Aspirin 300mg loading dose and O2 2L/min", "source_message_sequences": [1], "certainty": "HIGH"},
        },
        "referral_details": {
            "referral_reason": {"value": "Requires emergency cardiology catheterization evaluation", "source_message_sequences": [1], "certainty": "HIGH"},
            "requested_specialty": {"value": "Cardiology", "source_message_sequences": [1], "certainty": "HIGH"},
            "requested_department": {"value": "Adult Cardiology Unit", "source_message_sequences": [1], "certainty": "HIGH"},
            "requested_service": {"value": "Interventional Cardiology", "source_message_sequences": [1], "certainty": "HIGH"},
            "destination_hospital_id": {"value": dest_hospital_id, "source_message_sequences": [1], "certainty": "HIGH"},
            "urgency_level": {"value": "EMERGENCY", "source_message_sequences": [1], "certainty": "HIGH"},
            "relevant_clinical_context": {"value": "Patient stabilized on nasal cannula for transfer.", "source_message_sequences": [1], "certainty": "HIGH"},
        },
    }


def test_openai_provider_structured_output_and_json_object_fallback() -> None:
    """Verify json_schema structured output mode and safe json_object fallback via httpx."""
    seen_modes: list[str] = []

    def handler_with_fallback(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        resp_fmt = body["response_format"]["type"]
        seen_modes.append(resp_fmt)
        if resp_fmt == "json_schema":
            return httpx.Response(
                400,
                json={"error": {"message": "response_format type json_schema not supported"}},
            )
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-struct-1",
                "model": "gpt-4o-mini",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": json.dumps(_prompt_extraction_payload())},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 110, "completion_tokens": 90, "total_tokens": 200},
            },
        )

    provider = OpenAIChatProvider(
        provider_name="gemini",
        api_key="sk-test-struct-key-1234567890",
        model="gpt-4o-mini",
        base_url="https://api.openai.com/v1",
        timeout_seconds=5.0,
        transport=httpx.MockTransport(handler_with_fallback),
    )
    req = AIStructuredCompletionRequest(
        messages=[AIChatTurn(role="user", content="Extract referral.")],
        schema_name="referral_information_extraction",
        json_schema={"type": "object"},
    )
    res = provider.generate_structured_completion(req)
    assert seen_modes == ["json_schema", "json_object"]
    assert res.structured_mode == "json_object_fallback"
    assert res.parsed_payload["referral_details"]["urgency_level"]["value"] == "URGENT"

    # Malformed non-JSON string in structured mode is rejected safely
    bad_provider = OpenAIChatProvider(
        provider_name="gemini",
        api_key="sk-test-struct-key-1234567890",
        model="gpt-4o-mini",
        base_url="https://api.openai.com/v1",
        timeout_seconds=5.0,
        transport=httpx.MockTransport(
            lambda r: httpx.Response(
                200,
                json={
                    "choices": [
                        {"message": {"role": "assistant", "content": "{not valid json"}}
                    ]
                },
            )
        ),
    )
    with pytest.raises(AIProviderResponseError):
        bad_provider.generate_structured_completion(req)


def test_complete_and_partial_extraction_missing_fields_conflicts_and_reextraction(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Verify complete & partial extraction, missing/conflict handling, edits, and safe re-extraction."""
    admin_token, hospitals, cardiology = _bootstrap_network(api_client, db_session)
    uog = hospitals["UOG-CSH"]
    tash = hospitals["TASH"]

    _, ref_token = _create_liaison(
        api_client,
        admin_token,
        email="extract.ref@referrix-health.org",
        full_name="Extraction Referring Liaison",
        role="REFERRING_LIAISON",
        hospital_id=uog.id,
    )

    provider = FakeStructuredAIProvider()
    app.dependency_overrides[get_optional_ai_provider] = lambda: provider

    # 1. Partial extraction matching the prompt's sample patient note
    conv1_id = api_client.post(
        "/api/v1/ai/conversations",
        headers=_auth(ref_token),
        json={"title": "Cardiology Sample Referral"},
    ).json()["id"]

    msg_resp = api_client.post(
        f"/api/v1/ai/conversations/{conv1_id}/messages",
        headers=_auth(ref_token),
        json={
            "content": (
                "I have a 45-year-old male patient who has been experiencing chest pain and "
                "shortness of breath for two days. His blood pressure is 150/95. We need a "
                "cardiology evaluation because our hospital does not have the necessary specialist."
            )
        },
    )
    assert msg_resp.status_code == 201

    provider.structured_payload_queue.append(_prompt_extraction_payload())
    extract_resp = api_client.post(
        f"/api/v1/ai/conversations/{conv1_id}/extract",
        headers=_auth(ref_token),
    )
    assert extract_resp.status_code == 200, extract_resp.text
    draft = extract_resp.json()
    draft_id = draft["id"]

    # Explicit values populated, no hallucinated identifiers/labs/diagnoses
    sd = draft["structured_data"]
    assert sd["patient_identification"]["age"]["value"] == "45 years"
    assert sd["patient_identification"]["sex"]["value"] == "MALE"
    assert sd["patient_identification"]["patient_full_name"]["value"] is None
    assert sd["patient_identification"]["patient_full_name"]["verification_status"] == "MISSING"
    assert sd["patient_identification"]["patient_id"]["value"] is None
    assert sd["clinical_presentation"]["chief_complaint"]["value"] == "Chest pain and shortness of breath"
    assert sd["vital_signs"]["blood_pressure"]["value"]["value"] == "150/95"
    assert sd["vital_signs"]["blood_pressure"]["value"]["unit"] == "mmHg"
    assert sd["vital_signs"]["blood_pressure"]["value"]["original_text"] == "150/95"
    assert sd["referral_details"]["referring_hospital_id"]["value"] == str(uog.id)
    assert sd["referral_details"]["destination_hospital_id"]["value"] is None
    assert draft["required_specialty_id"] == str(cardiology.id)
    assert draft["summary"]["missing_fields_count"] > 0
    assert draft["summary"]["needs_verification_count"] >= 1
    assert "patient_identification.patient_full_name" in draft["missing_fields"]
    assert draft["extraction_status"] == DraftExtractionStatus.NEEDS_VERIFICATION.value

    # Draft remains a draft — zero Referral records created
    assert db_session.query(Referral).count() == 0
    db_draft = db_session.get(ReferralDraft, uuid.UUID(draft_id))
    assert db_draft is not None
    assert db_draft.working_diagnosis is None

    # 2. Human manually edits age and verifies blood_pressure + urgency_level; original AI snapshot preserved
    patch_resp = api_client.patch(
        f"/api/v1/ai/referral-drafts/{draft_id}",
        headers=_auth(ref_token),
        json={
            "updates": [
                {"path": "patient_identification.age", "value": "46 years", "mark_verified": True},
                {"path": "vital_signs.blood_pressure", "mark_verified": True},
                {"path": "referral_details.urgency_level", "value": "URGENT", "mark_verified": True},
            ]
        },
    )
    assert patch_resp.status_code == 200, patch_resp.text
    patched = patch_resp.json()
    patched_sd = patched["structured_data"]
    assert patched_sd["patient_identification"]["age"]["value"] == "46 years"
    assert patched_sd["patient_identification"]["age"]["verification_status"] == "HUMAN_CORRECTED"
    assert patched_sd["patient_identification"]["age"]["original_ai_value"] == "45 years"
    assert patched_sd["vital_signs"]["blood_pressure"]["verification_status"] == "HUMAN_VERIFIED"
    assert patched_sd["referral_details"]["urgency_level"]["verification_status"] == "HUMAN_VERIFIED"
    # Immutable original AI snapshot preserved
    assert (
        patched["original_extracted_data"]["patient_identification"]["age"]["value"] == "45 years"
    )

    # 3. Continue conversation with conflict & new vital sign, then re-extract -> human edits preserved!
    api_client.post(
        f"/api/v1/ai/conversations/{conv1_id}/messages",
        headers=_auth(ref_token),
        json={
            "content": "Updated note: SpO2 is 92%, though triage sheet listed age 44 and BP 130/85."
        },
    )
    reextract_payload = _prompt_extraction_payload()
    reextract_payload["patient_identification"]["age"] = {
        "value": "44 years",
        "source_message_sequences": [3],
        "certainty": "HIGH",
    }
    reextract_payload["vital_signs"]["oxygen_saturation"] = {
        "value": {"value": "92", "unit": "%", "original_text": "92%"},
        "source_message_sequences": [3],
        "certainty": "HIGH",
    }
    reextract_payload["clinical_presentation"]["clinical_observations"] = {
        "value": "BP later recorded as 130/85",
        "is_conflicting": True,
        "conflicts": [
            {"value": "BP 150/95 at presentation", "source_message_sequences": [1]},
            {"value": "BP 130/85 on repeat sheet", "source_message_sequences": [3]},
        ],
        "conflict_note": "Two different blood pressure observations reported; confirm current reading.",
    }
    provider.structured_payload_queue.append(reextract_payload)

    reextract_resp = api_client.post(
        f"/api/v1/ai/referral-drafts/{draft_id}/reextract",
        headers=_auth(ref_token),
    )
    assert reextract_resp.status_code == 200, reextract_resp.text
    reextracted = reextract_resp.json()
    re_sd = reextracted["structured_data"]
    # Human-edited & human-verified fields were NOT silently overwritten!
    assert re_sd["patient_identification"]["age"]["value"] == "46 years"
    assert re_sd["patient_identification"]["age"]["verification_status"] == "HUMAN_CORRECTED"
    assert "patient_identification.age" in reextracted["preserved_human_fields"]
    assert re_sd["vital_signs"]["blood_pressure"]["value"]["value"] == "150/95"
    assert re_sd["vital_signs"]["blood_pressure"]["verification_status"] == "HUMAN_VERIFIED"
    # New missing vital filled in, and conflict surfaced cleanly!
    assert re_sd["vital_signs"]["oxygen_saturation"]["value"]["value"] == "92"
    assert re_sd["vital_signs"]["oxygen_saturation"]["verification_status"] == "AI_EXTRACTED"
    assert reextracted["extraction_status"] == DraftExtractionStatus.HAS_CONFLICTS.value
    assert reextracted["summary"]["conflicting_fields_count"] == 1
    assert len(reextracted["conflicting_fields"]) == 1
    assert len(reextracted["conflicting_fields"][0]["candidates"]) == 2

    # 4. Complete extraction conversation verification across all 5 categories
    conv2_id = api_client.post(
        "/api/v1/ai/conversations",
        headers=_auth(ref_token),
        json={"title": "Complete STEMI Case"},
    ).json()["id"]
    api_client.post(
        f"/api/v1/ai/conversations/{conv2_id}/messages",
        headers=_auth(ref_token),
        json={"content": "Complete STEMI referral package details for Abebe Kebede."},
    )
    provider.structured_payload_queue.append(_complete_extraction_payload(str(tash.id)))
    full_resp = api_client.post(
        f"/api/v1/ai/conversations/{conv2_id}/extract",
        headers=_auth(ref_token),
    )
    assert full_resp.status_code == 200, full_resp.text
    full_draft = full_resp.json()
    assert full_draft["summary"]["missing_fields_count"] == 0
    assert full_draft["destination_hospital_id"] == str(tash.id)
    assert full_draft["structured_data"]["vital_signs"]["weight"]["value"]["unit"] == "kg"
    assert full_draft["structured_data"]["investigations_and_treatment"]["known_allergies"]["value"] == [
        "No known drug allergies"
    ]

    # Paginated draft listing & filter support
    list_page1 = api_client.get(
        "/api/v1/ai/referral-drafts?limit=1&offset=0",
        headers=_auth(ref_token),
    )
    assert list_page1.status_code == 200
    assert list_page1.json()["total"] == 2
    assert list_page1.json()["has_more"] is True

    conflicts_only = api_client.get(
        "/api/v1/ai/referral-drafts?has_conflicts=true",
        headers=_auth(ref_token),
    )
    assert conflicts_only.status_code == 200
    assert len(conflicts_only.json()["items"]) == 1
    assert conflicts_only.json()["items"][0]["id"] == draft_id

    # 5. Sensitive patient data MUST NOT appear in AuditLog details
    audit_rows = db_session.scalars(
        select(AuditLog).where(
            AuditLog.action.in_(
                [
                    "REFERRAL_DRAFT_EXTRACTED",
                    "REFERRAL_DRAFT_UPDATED",
                    "REFERRAL_DRAFT_REEXTRACTED",
                ]
            )
        )
    ).all()
    assert len(audit_rows) >= 3
    audit_blob = json.dumps([row.details or {} for row in audit_rows])
    for sensitive in ("Abebe Kebede", "PAT-ETH-7741", "+251911223344", "165/98", "150/95"):
        assert sensitive not in audit_blob


def test_extraction_validation_errors_provider_failures_and_strict_authorization(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Verify malformed outputs, provider errors, invalid vitals/urgency, RBAC, ownership, and inactive guards."""
    admin_token, hospitals, _ = _bootstrap_network(api_client, db_session)
    tash = hospitals["TASH"]
    uog = hospitals["UOG-CSH"]
    dm = hospitals["DM-CSH"]

    ref1_id, ref1_token = _create_liaison(
        api_client,
        admin_token,
        email="sec.ref1@referrix-health.org",
        full_name="Security Ref 1",
        role="REFERRING_LIAISON",
        hospital_id=tash.id,
    )
    ref1_detail = api_client.get(f"/api/v1/admin/users/{ref1_id}", headers=_auth(admin_token)).json()
    tash_assignment_id = ref1_detail["liaison_assignments"][0]["id"]

    _, ref2_token = _create_liaison(
        api_client,
        admin_token,
        email="sec.ref2@referrix-health.org",
        full_name="Security Ref 2",
        role="REFERRING_LIAISON",
        hospital_id=tash.id,
    )
    _, rec_token = _create_liaison(
        api_client,
        admin_token,
        email="sec.rec1@referrix-health.org",
        full_name="Security Receiving",
        role="RECEIVING_LIAISON",
        hospital_id=uog.id,
    )

    conv_id = api_client.post(
        "/api/v1/ai/conversations",
        headers=_auth(ref1_token),
        json={"title": "Security Extraction Thread"},
    ).json()["id"]

    # Add a direct message row without needing AI provider key first
    from app.models import ConversationMessage, MessageRole

    db_session.add(
        ConversationMessage(
            conversation_id=uuid.UUID(conv_id),
            sender_user_id=uuid.UUID(ref1_id),
            role=MessageRole.USER,
            sequence_number=1,
            content="52-year-old female with acute stroke symptoms, BP 180/100.",
        )
    )
    db_session.commit()

    # 1. Missing provider credentials -> 503 Service Unavailable, zero drafts saved
    unauth_prov_resp = api_client.post(
        f"/api/v1/ai/conversations/{conv_id}/extract",
        headers=_auth(ref1_token),
    )
    assert unauth_prov_resp.status_code == 503
    assert db_session.query(ReferralDraft).count() == 0

    # Inject controllable provider
    provider = FakeStructuredAIProvider()
    app.dependency_overrides[get_optional_ai_provider] = lambda: provider

    # 2. Provider timeout -> 504 Gateway Timeout
    provider.structured_payload_queue.append(AIProviderTimeoutError("Extraction timed out"))
    assert (
        api_client.post(
            f"/api/v1/ai/conversations/{conv_id}/extract",
            headers=_auth(ref1_token),
        ).status_code
        == 504
    )

    # 3. Malformed AI structured output (invalid schema types / non-list symptoms) -> 502
    provider.structured_payload_queue.append(
        {"clinical_presentation": {"presenting_symptoms": {"value": "should-be-list"}}}
    )
    assert (
        api_client.post(
            f"/api/v1/ai/conversations/{conv_id}/extract",
            headers=_auth(ref1_token),
        ).status_code
        == 502
    )
    assert db_session.query(ReferralDraft).count() == 0

    # 4. AI emits invalid urgency_level -> rejected cleanly (502), zero drafts saved
    bad_urgency = _prompt_extraction_payload()
    bad_urgency["referral_details"]["urgency_level"]["value"] = "SUPER_MEGA_URGENT"
    provider.structured_payload_queue.append(bad_urgency)
    assert (
        api_client.post(
            f"/api/v1/ai/conversations/{conv_id}/extract",
            headers=_auth(ref1_token),
        ).status_code
        == 502
    )

    # 5. AI emits invalid vital format -> rejected cleanly (502), zero drafts saved
    bad_vital = _prompt_extraction_payload()
    bad_vital["vital_signs"]["blood_pressure"]["value"] = {"value": "very high"}
    provider.structured_payload_queue.append(bad_vital)
    assert (
        api_client.post(
            f"/api/v1/ai/conversations/{conv_id}/extract",
            headers=_auth(ref1_token),
        ).status_code
        == 502
    )
    assert db_session.query(ReferralDraft).count() == 0

    # 6. Succeed cleanly once valid payload supplied
    provider.structured_payload_queue.append(_prompt_extraction_payload())
    ok_draft_resp = api_client.post(
        f"/api/v1/ai/conversations/{conv_id}/extract",
        headers=_auth(ref1_token),
    )
    assert ok_draft_resp.status_code == 200
    draft_id = ok_draft_resp.json()["id"]

    # 7. Human PATCH validation rejects invalid urgency & invalid vitals cleanly (422)
    assert (
        api_client.patch(
            f"/api/v1/ai/referral-drafts/{draft_id}",
            headers=_auth(ref1_token),
            json={"updates": [{"path": "referral_details.urgency_level", "value": "INVALID_TIER"}]},
        ).status_code
        == 422
    )
    for bad_path, bad_val in [
        ("vital_signs.blood_pressure", "high"),
        ("vital_signs.blood_pressure", "80/140"),
        ("vital_signs.oxygen_saturation", "150%"),
        ("vital_signs.heart_rate", "999 bpm"),
        ("vital_signs.temperature", "90 C"),
    ]:
        assert (
            api_client.patch(
                f"/api/v1/ai/referral-drafts/{draft_id}",
                headers=_auth(ref1_token),
                json={"updates": [{"path": bad_path, "value": bad_val}]},
            ).status_code
            == 422
        )

    # 8. Role, ownership & hospital isolation checks
    # Super Admin denied (403) on all referral draft/extraction endpoints
    assert api_client.get("/api/v1/ai/referral-drafts", headers=_auth(admin_token)).status_code == 403
    assert (
        api_client.post(
            f"/api/v1/ai/conversations/{conv_id}/extract",
            headers=_auth(admin_token),
        ).status_code
        == 403
    )
    assert (
        api_client.get(
            f"/api/v1/ai/referral-drafts/{draft_id}",
            headers=_auth(admin_token),
        ).status_code
        == 403
    )

    # Other liaison (rec_token at UOG) can view their own (empty) draft list (200),
    # but is strictly blocked (403) from ref1's conversation and draft
    rec_drafts_resp = api_client.get("/api/v1/ai/referral-drafts", headers=_auth(rec_token))
    assert rec_drafts_resp.status_code == 200
    assert rec_drafts_resp.json()["total"] == 0
    assert (
        api_client.post(
            f"/api/v1/ai/conversations/{conv_id}/extract",
            headers=_auth(rec_token),
        ).status_code
        == 403
    )
    assert (
        api_client.get(
            f"/api/v1/ai/referral-drafts/{draft_id}",
            headers=_auth(rec_token),
        ).status_code
        == 403
    )

    # Colleague ref2 at SAME hospital (TASH) cannot access conversation or draft (403)
    assert (
        api_client.post(
            f"/api/v1/ai/conversations/{conv_id}/extract",
            headers=_auth(ref2_token),
        ).status_code
        == 403
    )
    assert (
        api_client.get(
            f"/api/v1/ai/referral-drafts/{draft_id}",
            headers=_auth(ref2_token),
        ).status_code
        == 403
    )
    assert (
        api_client.patch(
            f"/api/v1/ai/referral-drafts/{draft_id}",
            headers=_auth(ref2_token),
            json={"updates": [{"path": "patient_identification.age", "value": "50"}]},
        ).status_code
        == 403
    )
    assert (
        api_client.post(
            f"/api/v1/ai/referral-drafts/{draft_id}/reextract",
            headers=_auth(ref2_token),
        ).status_code
        == 403
    )
    assert api_client.get("/api/v1/ai/referral-drafts", headers=_auth(ref2_token)).json()["items"] == []

    # Unauthorized hospital filter -> 403
    assert (
        api_client.get(
            f"/api/v1/ai/referral-drafts?hospital_id={dm.id}",
            headers=_auth(ref1_token),
        ).status_code
        == 403
    )

    # 9. Inactive liaison assignment -> immediate 403 on draft & extraction
    api_client.patch(
        f"/api/v1/admin/assignments/{tash_assignment_id}/status",
        headers=_auth(admin_token),
        json={"is_active": False},
    )
    assert (
        api_client.get(
            f"/api/v1/ai/referral-drafts/{draft_id}",
            headers=_auth(ref1_token),
        ).status_code
        == 403
    )
    assert (
        api_client.patch(
            f"/api/v1/ai/referral-drafts/{draft_id}",
            headers=_auth(ref1_token),
            json={"updates": [{"path": "patient_identification.age", "value": "48"}]},
        ).status_code
        == 403
    )
    assert (
        api_client.post(
            f"/api/v1/ai/referral-drafts/{draft_id}/reextract",
            headers=_auth(ref1_token),
        ).status_code
        == 403
    )

    # Re-enable assignment, then test inactive hospital blocks access immediately (403)
    api_client.patch(
        f"/api/v1/admin/assignments/{tash_assignment_id}/status",
        headers=_auth(admin_token),
        json={"is_active": True},
    )
    assert (
        api_client.get(
            f"/api/v1/ai/referral-drafts/{draft_id}",
            headers=_auth(ref1_token),
        ).status_code
        == 200
    )

    api_client.patch(
        f"/api/v1/admin/hospitals/{tash.id}/status",
        headers=_auth(admin_token),
        json={"is_active": False},
    )
    assert (
        api_client.get(
            f"/api/v1/ai/referral-drafts/{draft_id}",
            headers=_auth(ref1_token),
        ).status_code
        == 403
    )
    assert (
        api_client.post(
            f"/api/v1/ai/conversations/{conv_id}/extract",
            headers=_auth(ref1_token),
        ).status_code
        == 403
    )


def test_extraction_provider_unified_openai_credentials() -> None:
    """Verify AI extraction shares the unified backend OpenAI credentials without Gemini config."""
    unconfigured = Settings(
        _env_file=None,
        OPENAI_API_KEY=None,
        AI_API_KEY=None,
        AI_EXTRACTION_API_KEY=None,
    )
    assert unconfigured.effective_extraction_provider == "openai"
    assert unconfigured.effective_extraction_model == "gpt-4o-mini"
    assert unconfigured.is_extraction_ai_configured is False
    status_missing = get_extraction_provider_status(unconfigured)
    assert status_missing.provider == "openai"
    assert status_missing.available is False
    assert "OPENAI_API_KEY" in status_missing.message
    with pytest.raises(AINotConfiguredError):
        create_extraction_provider(unconfigured)

    placeholder_openai = Settings(
        _env_file=None,
        OPENAI_API_KEY="replace-with-your-openai-api-key",
    )
    assert placeholder_openai.is_extraction_ai_configured is False

    bad_url = Settings(
        _env_file=None,
        OPENAI_API_KEY="sk-valid-mock-secret-value-1234567890",
        AI_BASE_URL="http://insecure.remote.example/v1",
    )
    assert bad_url.is_extraction_ai_configured is False
    assert "https://" in (bad_url.extraction_ai_configuration_issue or "")

    openai_secret = "sk-proj-MockUnifiedOpenAISecret1234567890"
    unified_cfg = Settings(
        _env_file=None,
        AI_PROVIDER="openai",
        AI_EXTRACTION_PROVIDER="openai",
        OPENAI_API_KEY=openai_secret,
        OPENAI_MODEL="gpt-4o-mini",
    )
    assert unified_cfg.is_ai_configured is True
    assert unified_cfg.is_extraction_ai_configured is True
    assert unified_cfg.effective_extraction_api_key == unified_cfg.effective_ai_api_key
    assert unified_cfg.effective_extraction_model == "gpt-4o-mini"
    ext_status = get_extraction_provider_status(unified_cfg)
    assert ext_status.available is True
    assert ext_status.provider == "openai"
    assert ext_status.model == "gpt-4o-mini"
    assert openai_secret not in ext_status.model_dump_json()

    ext_client = create_extraction_provider(unified_cfg)
    assert isinstance(ext_client, OpenAIChatProvider)
    assert ext_client.provider_name == "openai"
    assert ext_client.model_name == "gpt-4o-mini"

    kproj_malformed = "k-proj-MissingLeadingS1234567890"
    redacted = sanitize_provider_error_text(
        f"Authorization: Bearer {openai_secret} malformed={kproj_malformed}",
        (openai_secret,),
    )
    assert openai_secret not in redacted
    assert kproj_malformed not in redacted
    assert "REDACTED" in redacted


def test_openai_provider_structured_output_refusal_malformed_rate_limit_and_timeout() -> None:
    """Verify OpenAI chat completions structured JSON output, schema fallback, and error classification."""
    openai_secret = "sk-proj-MockTransportKey1234567890abcd"
    extraction_schema = RawAIExtractionEnvelope.model_json_schema()
    captured_bodies: list[dict] = []

    def success_handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["Authorization"] == f"Bearer {openai_secret}"
        body = json.loads(request.content.decode("utf-8"))
        captured_bodies.append(body)
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-extract-001",
                "model": "gpt-4o-mini",
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": json.dumps(_prompt_extraction_payload()),
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 310,
                    "completion_tokens": 205,
                    "total_tokens": 515,
                },
            },
        )

    provider = OpenAIChatProvider(
        provider_name="gemini",
        api_key=openai_secret,
        model="gpt-4o-mini",
        base_url="https://api.openai.com/v1",
        timeout_seconds=10.0,
        transport=httpx.MockTransport(success_handler),
    )
    req = AIStructuredCompletionRequest(
        messages=[
            AIChatTurn(role="system", content="Extract referral facts strictly."),
            AIChatTurn(role="user", content="45-year-old male with chest pain, BP 150/95."),
        ],
        schema_name="referral_information_extraction",
        json_schema=extraction_schema,
        max_tokens=1600,
        temperature=0.0,
    )
    res = provider.generate_structured_completion(req)
    assert res.provider_name == "gemini"
    assert res.model_name == "gpt-4o-mini"
    assert res.structured_mode == "json_schema"
    assert res.usage is not None and res.usage.total_tokens == 515
    assert res.parsed_payload["referral_details"]["urgency_level"]["value"] == "URGENT"

    sent = captured_bodies[0]
    assert sent["model"] == "gpt-4o-mini"
    assert sent["response_format"]["type"] == "json_schema"
    assert sent["response_format"]["json_schema"]["name"] == "referral_information_extraction"

    # Fallback to json_object mode when upstream returns HTTP 400 complaining about response_format/json_schema
    retry_payloads: list[dict] = []

    def fallback_handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode("utf-8"))
        retry_payloads.append(payload)
        if payload["response_format"]["type"] == "json_schema":
            return httpx.Response(
                400,
                json={"error": {"type": "invalid_request_error", "message": "Invalid schema for response_format json_schema"}},
            )
        return httpx.Response(
            200,
            json={
                "model": "gpt-4o-mini",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": json.dumps(_prompt_extraction_payload())},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    fallback_res = OpenAIChatProvider(
        provider_name="gemini",
        api_key=openai_secret,
        model="gpt-4o-mini",
        base_url="https://api.openai.com/v1",
        timeout_seconds=10.0,
        transport=httpx.MockTransport(fallback_handler),
    ).generate_structured_completion(req)
    assert len(retry_payloads) == 2
    assert retry_payloads[1]["response_format"] == {"type": "json_object"}
    assert fallback_res.structured_mode == "json_object_fallback"

    # Refusals, malformed JSON, non-object JSON, empty content
    for bad_resp in [
        httpx.Response(200, content=b"not-json"),
        httpx.Response(200, json={"choices": []}),
        httpx.Response(200, json={"choices": [{"message": {"refusal": "Policy block"}, "finish_reason": "stop"}]}),
        httpx.Response(200, json={"choices": [{"message": {"content": "{not-valid-json"}, "finish_reason": "stop"}]}),
        httpx.Response(200, json={"choices": [{"message": {"content": '["array_not_object"]'}, "finish_reason": "stop"}]}),
        httpx.Response(200, json={"choices": [{"message": {"content": '{"partial": '}, "finish_reason": "length"}]}),
    ]:
        with pytest.raises(AIProviderResponseError):
            OpenAIChatProvider(
                provider_name="gemini",
                api_key=openai_secret,
                model="gpt-4o-mini",
                base_url="https://api.openai.com/v1",
                timeout_seconds=5.0,
                transport=httpx.MockTransport(lambda r, resp=bad_resp: resp),
            ).generate_structured_completion(req)

    # HTTP 429 transient rate limit with Retry-After
    with pytest.raises(AIProviderRateLimitError) as rate_exc:
        OpenAIChatProvider(
            provider_name="gemini",
            api_key=openai_secret,
            model="gpt-4o-mini",
            base_url="https://api.openai.com/v1",
            timeout_seconds=5.0,
            transport=httpx.MockTransport(
                lambda r: httpx.Response(
                    429,
                    headers={"Retry-After": "17"},
                    json={"error": {"type": "requests", "code": "rate_limit_exceeded", "message": "Rate limit reached"}},
                )
            ),
        ).generate_structured_completion(req)
    assert rate_exc.value.retry_after_seconds == 17

    # HTTP 429 insufficient_quota distinct from rate limit
    with pytest.raises(AIProviderQuotaError) as quota_exc:
        OpenAIChatProvider(
            provider_name="gemini",
            api_key=openai_secret,
            model="gpt-4o-mini",
            base_url="https://api.openai.com/v1",
            timeout_seconds=5.0,
            transport=httpx.MockTransport(
                lambda r: httpx.Response(
                    429,
                    json={"error": {"type": "insufficient_quota", "code": "insufficient_quota", "message": "You exceeded your current quota."}},
                )
            ),
        ).generate_structured_completion(req)
    assert "insufficient_quota" in str(quota_exc.value)

    # HTTP 401 auth failure without leaking API key
    with pytest.raises(AIProviderAuthenticationError) as auth_exc:
        OpenAIChatProvider(
            provider_name="gemini",
            api_key=openai_secret,
            model="gpt-4o-mini",
            base_url="https://api.openai.com/v1",
            timeout_seconds=5.0,
            transport=httpx.MockTransport(
                lambda r: httpx.Response(
                    401,
                    json={"error": {"type": "invalid_request_error", "code": "invalid_api_key", "message": f"Incorrect API key provided: {openai_secret}"}},
                )
            ),
        ).generate_structured_completion(req)
    assert isinstance(auth_exc.value, AIProviderUpstreamError)
    assert "invalid_api_key" in str(auth_exc.value)
    assert openai_secret not in str(auth_exc.value)

    # HTTP 404 model_not_found
    with pytest.raises(AIProviderModelError) as model_exc:
        OpenAIChatProvider(
            provider_name="gemini",
            api_key=openai_secret,
            model="gpt-4o-mini",
            base_url="https://api.openai.com/v1",
            timeout_seconds=5.0,
            transport=httpx.MockTransport(
                lambda r: httpx.Response(
                    404,
                    json={"error": {"type": "invalid_request_error", "code": "model_not_found", "message": "The model does not exist"}},
                )
            ),
        ).generate_structured_completion(req)
    assert "model_not_found" in str(model_exc.value)

    # HTTP 400 token/context limit
    with pytest.raises(AIProviderContextLimitError):
        OpenAIChatProvider(
            provider_name="gemini",
            api_key=openai_secret,
            model="gpt-4o-mini",
            base_url="https://api.openai.com/v1",
            timeout_seconds=5.0,
            transport=httpx.MockTransport(
                lambda r: httpx.Response(
                    400,
                    json={
                        "error": {
                            "type": "invalid_request_error",
                            "code": "context_length_exceeded",
                            "message": "This model's maximum context length is exceeded.",
                        }
                    },
                )
            ),
        ).generate_structured_completion(req)

    # Timeout handling
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("OpenAI read timeout", request=request)

    with pytest.raises(AIProviderTimeoutError):
        OpenAIChatProvider(
            provider_name="gemini",
            api_key=openai_secret,
            model="gpt-4o-mini",
            base_url="https://api.openai.com/v1",
            timeout_seconds=1.0,
            transport=httpx.MockTransport(timeout_handler),
        ).generate_structured_completion(req)


def test_openai_end_to_end_extraction_pipeline_conflicts_missing_and_pydantic_failures(
    api_client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify full POST /extract pipeline backed by mocked OpenAI HTTP responses & Pydantic checks."""
    admin_token, hospitals, _ = _bootstrap_network(api_client, db_session)
    uog = hospitals["UOG-CSH"]
    _, ref_token = _create_liaison(
        api_client,
        admin_token,
        email="openai.e2e.ref@referrix-health.org",
        full_name="OpenAI E2E Liaison",
        role="REFERRING_LIAISON",
        hospital_id=uog.id,
    )

    conv_id = api_client.post(
        "/api/v1/ai/conversations",
        headers=_auth(ref_token),
        json={"title": "OpenAI Conflicting Referral Test"},
    ).json()["id"]
    app.dependency_overrides[get_optional_ai_provider] = lambda: FakeStructuredAIProvider()
    msg_resp = api_client.post(
        f"/api/v1/ai/conversations/{conv_id}/messages",
        headers=_auth(ref_token),
        json={
            "content": (
                "Earlier note listed female age 45 with BP 150/95 and chest pain; "
                "later bedside re-check noted age 46 and cardiology consultation requested."
            )
        },
    )
    assert msg_resp.status_code == 201
    app.dependency_overrides.pop(get_optional_ai_provider, None)

    conflicting_extraction_payload = {
        "patient_identification": {
            "age": {
                "value": None,
                "is_conflicting": True,
                "conflicts": [
                    {"value": "45 years", "source_message_sequences": [1]},
                    {"value": "46 years", "source_message_sequences": [1]},
                ],
                "conflict_note": "Note mentions both 45 and 46 years; please verify exact age.",
                "source_message_sequences": [1],
                "certainty": "LOW",
            },
            "sex": {"value": "FEMALE", "source_message_sequences": [1], "certainty": "HIGH"},
        },
        "clinical_presentation": {
            "chief_complaint": {"value": "Chest pain", "source_message_sequences": [1], "certainty": "HIGH"},
            "presenting_symptoms": {"value": ["chest pain"], "source_message_sequences": [1], "certainty": "HIGH"},
        },
        "vital_signs": {
            "blood_pressure": {
                "value": {"value": "150/95", "unit": "mmHg", "original_text": "BP 150/95"},
                "source_message_sequences": [1],
                "certainty": "HIGH",
            }
        },
        "referral_details": {
            "referral_reason": {
                "value": "Cardiology consultation requested",
                "source_message_sequences": [1],
                "certainty": "HIGH",
            },
            "requested_specialty": {
                "value": "Cardiology",
                "source_message_sequences": [1],
                "certainty": "HIGH",
            },
            "urgency_level": {
                "value": "URGENT",
                "source_message_sequences": [1],
                "certainty": "MEDIUM",
            },
        },
    }

    openai_secret = "sk-proj-MockE2EPipelineSecret987654321"
    queued_responses: list[httpx.Response | Exception] = [
        # 1. Valid OpenAI structured output with missing identity & conflicting age
        httpx.Response(
            200,
            json={
                "id": "chatcmpl-e2e-1",
                "model": "gpt-4o-mini",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": json.dumps(conflicting_extraction_payload)},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 240, "completion_tokens": 180, "total_tokens": 420},
            },
        ),
        # 2. Valid JSON syntax from OpenAI, but invalid Pydantic enum fails RawAIExtractionEnvelope -> 502
        httpx.Response(
            200,
            json={
                "model": "gpt-4o-mini",
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": json.dumps(
                                {
                                    "referral_details": {
                                        "urgency_level": {
                                            "value": "INVALID_PRIORITY_ENUM",
                                            "source_message_sequences": [1],
                                        }
                                    }
                                }
                            ),
                        },
                        "finish_reason": "stop",
                    }
                ],
            },
        ),
        # 3. OpenAI refusal -> 502
        httpx.Response(
            200,
            json={
                "model": "gpt-4o-mini",
                "choices": [{"index": 0, "message": {"refusal": "Safety refusal"}, "finish_reason": "stop"}],
            },
        ),
        # 4. Rate limit -> 429 with Retry-After
        httpx.Response(
            429,
            headers={"Retry-After": "11"},
            json={"error": {"type": "requests", "code": "rate_limit_exceeded", "message": "Rate limit"}},
        ),
        # 5. Timeout -> 504
        httpx.ReadTimeout("Upstream OpenAI timeout"),
    ]

    def e2e_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == f"Bearer {openai_secret}"
        assert request.url.path == "/v1/chat/completions"
        nxt = queued_responses.pop(0)
        if isinstance(nxt, Exception):
            raise httpx.ReadTimeout(str(nxt), request=request)
        return nxt

    openai_settings = Settings(
        _env_file=None,
        AI_PROVIDER="openai",
        AI_EXTRACTION_PROVIDER="openai",
        OPENAI_API_KEY=openai_secret,
        OPENAI_MODEL="gpt-4o-mini",
    )
    monkeypatch.setattr("app.api.v1.endpoints.ai_extraction.get_settings", lambda: openai_settings)
    real_httpx_client = httpx.Client
    monkeypatch.setattr(
        "app.services.ai._http.httpx.Client",
        lambda **kwargs: real_httpx_client(
            timeout=kwargs.get("timeout"),
            transport=httpx.MockTransport(e2e_handler),
        ),
    )

    ok_resp = api_client.post(f"/api/v1/ai/conversations/{conv_id}/extract", headers=_auth(ref_token))
    assert ok_resp.status_code == 200
    body = ok_resp.json()
    assert body["last_extracted_model"] == "gpt-4o-mini"
    assert body["structured_data"]["patient_identification"]["age"]["verification_status"] == "CONFLICTING"
    assert body["structured_data"]["patient_identification"]["patient_full_name"]["value"] is None
    assert "patient_identification.patient_full_name" in body["missing_fields"]
    assert body["summary"]["conflicting_fields_count"] >= 1

    # Invalid Pydantic enum in OpenAI response must be rejected (502), never silently stored
    bad_enum_resp = api_client.post(f"/api/v1/ai/conversations/{conv_id}/extract", headers=_auth(ref_token))
    assert bad_enum_resp.status_code == 502

    refusal_resp = api_client.post(f"/api/v1/ai/conversations/{conv_id}/extract", headers=_auth(ref_token))
    assert refusal_resp.status_code == 502

    rate_resp = api_client.post(f"/api/v1/ai/conversations/{conv_id}/extract", headers=_auth(ref_token))
    assert rate_resp.status_code == 429
    assert rate_resp.headers.get("retry-after") == "11"

    timeout_resp = api_client.post(f"/api/v1/ai/conversations/{conv_id}/extract", headers=_auth(ref_token))
    assert timeout_resp.status_code == 504

    audit_entry = db_session.scalar(
        select(AuditLog)
        .where(AuditLog.action == "REFERRAL_DRAFT_EXTRACTED")
        .order_by(AuditLog.created_at.desc())
    )
    assert audit_entry is not None
    assert audit_entry.details is not None
    assert audit_entry.details.get("provider_name") == "openai"


def test_gemini_provider_structured_output_and_fallback_unit() -> None:
    """Verify native Gemini structured extraction (responseJsonSchema + schema-guided fallback)."""
    gemini_secret = "AIzaMockGeminiExtractSecretKey1234567890"
    extraction_schema = RawAIExtractionEnvelope.model_json_schema()

    seen_bodies: list[dict] = []

    def fallback_transport(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-goog-api-key"] == gemini_secret
        assert request.url.path == "/v1beta/models/gemini-3.5-flash-lite:generateContent"
        body = json.loads(request.content.decode("utf-8"))
        seen_bodies.append(body)
        if "responseJsonSchema" in body.get("generationConfig", {}):
            return httpx.Response(
                400,
                json={
                    "error": {
                        "code": 400,
                        "status": "INVALID_ARGUMENT",
                        "message": "The specified schema produces a constraint that has too many states for serving.",
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "modelVersion": "gemini-3.5-flash-lite",
                "candidates": [
                    {
                        "content": {
                            "parts": [{"text": json.dumps(_prompt_extraction_payload())}],
                        },
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {"promptTokenCount": 210, "candidatesTokenCount": 140, "totalTokenCount": 350},
            },
        )

    gemini_client = GeminiProvider(
        provider_name="gemini",
        api_key=gemini_secret,
        model="gemini-3.5-flash-lite",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        timeout_seconds=10.0,
        transport=httpx.MockTransport(fallback_transport),
    )
    structured_res = gemini_client.generate_structured_completion(
        AIStructuredCompletionRequest(
            messages=[
                AIChatTurn(role="system", content="Extract referral fields strictly."),
                AIChatTurn(role="user", content="45yo male chest pain BP 150/95 Cardiology"),
            ],
            schema_name="referral_information_extraction",
            json_schema=extraction_schema,
            max_tokens=1600,
            temperature=0.0,
        )
    )
    assert structured_res.provider_name == "gemini"
    assert structured_res.model_name == "gemini-3.5-flash-lite"
    assert structured_res.structured_mode == "json_object_fallback"
    assert len(seen_bodies) == 2
    assert "responseJsonSchema" in seen_bodies[0]["generationConfig"]
    assert seen_bodies[1]["generationConfig"]["responseMimeType"] == "application/json"
    assert "responseJsonSchema" not in seen_bodies[1]["generationConfig"]


def test_gemini_extraction_endpoint_and_audit(
    api_client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify full /extract endpoint using Gemini configuration via provider factory."""
    gemini_secret = "AIzaMockGeminiExtractSecretKey1234567890"
    admin_token, hospitals, _ = _bootstrap_network(api_client, db_session)
    tash = hospitals["TASH"]
    _, ref_token = _create_liaison(
        api_client,
        admin_token,
        email="gemini.e2e.extract@referrix-health.org",
        full_name="Gemini Extraction Liaison",
        role="REFERRING_LIAISON",
        hospital_id=tash.id,
    )
    conv_id = api_client.post(
        "/api/v1/ai/conversations",
        headers=_auth(ref_token),
        json={"title": "Gemini Extraction Pipeline Test"},
    ).json()["id"]

    app.dependency_overrides[get_optional_ai_provider] = lambda: FakeStructuredAIProvider()
    msg_resp = api_client.post(
        f"/api/v1/ai/conversations/{conv_id}/messages",
        headers=_auth(ref_token),
        json={
            "content": (
                "45-year-old male with chest pain for 2 days, BP 150/95, needs Cardiology. "
                "Later update noted age 47."
            )
        },
    )
    assert msg_resp.status_code == 201
    app.dependency_overrides.pop(get_optional_ai_provider, None)

    conflicting_payload = _prompt_extraction_payload()
    conflicting_payload["patient_identification"]["age"] = {
        "value": None,
        "is_conflicting": True,
        "conflicts": [
            {"value": "45 years", "source_message_sequences": [1]},
            {"value": "47 years", "source_message_sequences": [1]},
        ],
        "conflict_note": "Conflicting age mentioned (45 vs 47); please verify.",
        "source_message_sequences": [1],
        "certainty": "LOW",
    }

    gemini_settings = Settings(
        _env_file=None,
        AI_PROVIDER="gemini",
        AI_EXTRACTION_PROVIDER="gemini",
        GEMINI_API_KEY=gemini_secret,
        GEMINI_MODEL="gemini-3.5-flash-lite",
    )
    assert isinstance(create_extraction_provider(gemini_settings), GeminiProvider)
    monkeypatch.setattr("app.api.v1.endpoints.ai_extraction.get_settings", lambda: gemini_settings)
    real_httpx_client = httpx.Client
    monkeypatch.setattr(
        "app.services.ai._http.httpx.Client",
        lambda **kwargs: real_httpx_client(
            timeout=kwargs.get("timeout"),
            transport=httpx.MockTransport(
                lambda r: httpx.Response(
                    200,
                    json={
                        "modelVersion": "gemini-3.5-flash-lite",
                        "candidates": [
                            {
                                "content": {
                                    "parts": [{"text": json.dumps(conflicting_payload)}],
                                },
                                "finishReason": "STOP",
                            }
                        ],
                    },
                )
            ),
        ),
    )

    extract_resp = api_client.post(
        f"/api/v1/ai/conversations/{conv_id}/extract",
        headers=_auth(ref_token),
    )
    assert extract_resp.status_code == 200, extract_resp.text
    body = extract_resp.json()
    assert body["last_extracted_model"] == "gemini-3.5-flash-lite"
    assert body["structured_data"]["patient_identification"]["age"]["verification_status"] == "CONFLICTING"
    assert body["structured_data"]["patient_identification"]["patient_full_name"]["value"] is None
    assert "patient_identification.patient_full_name" in body["missing_fields"]

    audit_entry = db_session.scalar(
        select(AuditLog)
        .where(AuditLog.action == "REFERRAL_DRAFT_EXTRACTED")
        .order_by(AuditLog.created_at.desc())
    )
    assert audit_entry is not None
    assert audit_entry.details is not None
    assert audit_entry.details.get("provider_name") == "gemini"


