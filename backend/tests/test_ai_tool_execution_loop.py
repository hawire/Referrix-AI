"""Phase 4 Checkpoint 3 tests: Bounded Gemini DB tool-execution loop, grounding, and error handling."""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
import json
import logging
import time
import uuid

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.seed import seed_hospitals
from app.db.session import dispose_engine, init_engine
from app.main import app
from app.models import (
    AuditLog,
    Hospital,
    HospitalDepartment,
    HospitalResource,
    Notification,
    Referral,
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
    AIChatTurn,
    AICompletionRequest,
    AICompletionResponse,
    AIProviderClient,
    AIProviderContextLimitError,
    AIProviderResponseError,
    AIProviderTimeoutError,
    AITokenUsage,
    AIToolExecutionContext,
    AIToolExecutionError,
    AIToolRegistry,
    ApprovedAITool,
    GeminiProvider,
    StrictToolInputModel,
    run_tool_calling_completion,
)
from app.services.ai.db_tools import scoped_db_statement_timeout
from app.services.user_service import create_initial_super_admin

TEST_JWT_SECRET = "test-only-referrix-cp3-tool-loop-secret-32chars"
FAKE_GEMINI_SECRET = "AIzaMockCheckpoint3LoopSecretNeverLeak1234"


class _DummyListInput(StrictToolInputModel):
    count: int = 5


class _DummyQueryInput(StrictToolInputModel):
    topic: str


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


def _seed_loop_network(db: Session, api_client: TestClient) -> dict:
    seed_hospitals(db)
    admin = create_initial_super_admin(
        db,
        email="cp3.admin@referrix-health.org",
        full_name="CP3 Admin",
        password="AdminStrongPass!2026",
    )
    db.commit()
    admin_token = _login(api_client, "cp3.admin@referrix-health.org", "AdminStrongPass!2026")
    hospitals = {h.code: h for h in db.scalars(select(Hospital)).all()}
    uog = hospitals["UOG-CSH"]
    tash = hospitals["TASH"]
    fh = hospitals["FH-CSH"]

    cardio = Specialty(code="CARDIO", name="Cardiology", category="Medical", is_active=True)
    db.add(cardio)
    db.flush()

    tash_dept = HospitalDepartment(
        hospital_id=tash.id,
        specialty_id=cardio.id,
        name="Adult Cardiology",
        code="TASH-CARD",
        is_active=True,
    )
    db.add(tash_dept)
    db.flush()

    now = datetime.now(timezone.utc)
    db.add(
        HospitalResource(
            hospital_id=tash.id,
            department_id=tash_dept.id,
            specialty_id=cardio.id,
            resource_type=ResourceType.ICU_BED,
            name="Cardiac ICU",
            code="TASH-CICU",
            total_capacity=8,
            available_capacity=2,
            unit="beds",
            availability_status=ResourceAvailabilityStatus.LIMITED,
            verification_status=VerificationStatus.VERIFIED,
            is_demo_data=False,
            verified_at=now - timedelta(hours=3),
            is_active=True,
        )
    )
    db.commit()

    users: dict[str, tuple[User, str]] = {}
    for role, hosp, key in (
        (UserRole.REFERRING_LIAISON, uog, "uog_ref"),
        (UserRole.RECEIVING_LIAISON, tash, "tash_recv"),
    ):
        email = f"cp3.{key}@referrix-health.org"
        resp = api_client.post(
            "/api/v1/admin/users",
            headers=_auth_header(admin_token),
            json={
                "email": email,
                "full_name": f"CP3 {key}",
                "password": "LiaisonPass!2026",
                "role": role.value,
                "primary_hospital_id": str(hosp.id),
            },
        )
        assert resp.status_code == 201, resp.text
        user_obj = db.scalar(select(User).where(User.email == email))
        assert user_obj is not None
        users[key] = (user_obj, _login(api_client, email, "LiaisonPass!2026"))

    uog_user, uog_token = users["uog_ref"]
    tash_user, tash_token = users["tash_recv"]

    ref = Referral(
        referral_code="REF-2026-CP3-001",
        referring_hospital_id=uog.id,
        current_receiving_hospital_id=tash.id,
        created_by_user_id=uog_user.id,
        required_specialty_id=cardio.id,
        status=ReferralStatus.REFERRAL_SUBMITTED,
        urgency_level=UrgencyLevel.URGENT,
        patient_synthetic_ref="Private Name (MRN-555)",
        clinical_summary="Patient: Private Name, +251911223344",
        submitted_at=now - timedelta(hours=4),
    )
    restricted_ref = Referral(
        referral_code="REF-2026-CP3-FH-999",
        referring_hospital_id=fh.id,
        current_receiving_hospital_id=tash.id,
        created_by_user_id=tash_user.id,
        required_specialty_id=cardio.id,
        status=ReferralStatus.ACCEPTED,
        urgency_level=UrgencyLevel.CRITICAL,
        patient_synthetic_ref="Restricted Patient",
        clinical_summary="Restricted clinical note",
        submitted_at=now - timedelta(hours=1),
    )
    db.add_all([ref, restricted_ref])
    db.flush()

    db.add(
        Notification(
            recipient_user_id=uog_user.id,
            hospital_id=uog.id,
            referral_id=ref.id,
            notification_type="REFERRAL_SUBMITTED",
            title="Submitted REF-2026-CP3-001",
            message="Referral REF-2026-CP3-001 awaiting review; phone +251911223344.",
            is_read=False,
        )
    )
    db.commit()

    return {
        "admin_token": admin_token,
        "uog": uog,
        "tash": tash,
        "fh": fh,
        "uog_user": uog_user,
        "uog_token": uog_token,
        "tash_user": tash_user,
        "tash_token": tash_token,
        "ref": ref,
        "restricted_ref": restricted_ref,
    }


def test_loop_safeguards_repeated_calls_duplicate_ids_size_and_time_bounds() -> None:
    """Verify repeat-cycle blocking, call ID deduplication, max_tool_calls, timeout, and size truncation."""
    call_counter = {"query_count": 0}

    def query_handler(args: _DummyQueryInput, ctx: AIToolExecutionContext) -> dict:
        del ctx
        call_counter["query_count"] += 1
        return {"topic": args.topic, "ok": True}

    def big_list_handler(args: _DummyListInput, ctx: AIToolExecutionContext) -> dict:
        del ctx
        return {
            "items": [{"idx": i, "payload": "X" * 300} for i in range(args.count)]
        }

    registry = AIToolRegistry(
        [
            ApprovedAITool(
                name="lookup_topic",
                description="Lookup topic.",
                input_schema=_DummyQueryInput,
                handler=query_handler,
            ),
            ApprovedAITool(
                name="list_many",
                description="Return many items.",
                input_schema=_DummyListInput,
                handler=big_list_handler,
            ),
        ]
    )
    ctx = AIToolExecutionContext(
        user_id=uuid.uuid4(),
        hospital_id=uuid.uuid4(),
        authorized_hospital_ids=frozenset(),
    )

    # 1. Duplicate/missing IDs + strict ordering across parallel tool calls in one response.
    captured_order: list[dict] = []
    parallel_resps = [
        httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [
                                {"functionCall": {"id": "dup_id", "name": "lookup_topic", "args": {"topic": "alpha"}}},
                                {"functionCall": {"id": "dup_id", "name": "lookup_topic", "args": {"topic": "beta"}}},
                                {"functionCall": {"name": "lookup_topic", "args": {"topic": "gamma"}}},
                            ],
                        },
                        "finishReason": "STOP",
                    }
                ]
            },
        ),
        httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"role": "model", "parts": [{"text": "All 3 topics ordered cleanly."}]}, "finishReason": "STOP"}
                ]
            },
        ),
    ]
    provider = GeminiProvider(
        api_key=FAKE_GEMINI_SECRET,
        model="gemini-3.5-flash-lite",
        transport=httpx.MockTransport(
            lambda r: (captured_order.append(json.loads(r.content.decode("utf-8"))) or parallel_resps.pop(0))
        ),
    )
    res_parallel = run_tool_calling_completion(
        provider=provider,
        request=AICompletionRequest(messages=[AIChatTurn(role="user", content="Lookup alpha, beta, gamma")]),
        registry=registry,
        context=ctx,
    )
    assert res_parallel.rounds_executed == 2
    assert len(res_parallel.executed_tools) == 3
    # Every call record must receive a unique non-colliding call_id.
    recorded_ids = [r.call_id for r in res_parallel.executed_tools]
    assert len(set(recorded_ids)) == 3
    # Round 2 functionResponse ordering matches Round 1 functionCall order strictly.
    r2_tool_parts = captured_order[1]["contents"][2]["parts"]
    assert [p["functionResponse"]["response"]["result"]["topic"] for p in r2_tool_parts] == [
        "alpha",
        "beta",
        "gamma",
    ]
    # First dup_id kept as upstream id; colliding second/missing dup_id had provider id suppressed.
    assert r2_tool_parts[0]["functionResponse"]["id"] == "dup_id"
    assert "id" not in r2_tool_parts[1]["functionResponse"]
    assert "id" not in r2_tool_parts[2]["functionResponse"]

    # 2. Repeated identical tool-call cycle protection: handler executes ONCE, 1st repeat returns error, 2nd aborts.
    call_counter["query_count"] = 0
    captured_repeat: list[dict] = []
    repeat_resps = [
        httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [{"functionCall": {"name": "lookup_topic", "args": {"topic": "repeat"}}}],
                        },
                        "finishReason": "STOP",
                    }
                ]
            },
        )
        for _ in range(4)
    ]
    repeat_provider = GeminiProvider(
        api_key=FAKE_GEMINI_SECRET,
        model="gemini-3.5-flash-lite",
        transport=httpx.MockTransport(
            lambda r: (captured_repeat.append(json.loads(r.content.decode("utf-8"))) or repeat_resps.pop(0))
        ),
    )
    with pytest.raises(AIProviderResponseError, match="repeated tool-call cycle"):
        run_tool_calling_completion(
            provider=repeat_provider,
            request=AICompletionRequest(messages=[AIChatTurn(role="user", content="Loop test")]),
            registry=registry,
            context=ctx,
            max_rounds=4,
            max_duplicate_calls=1,
        )
    assert call_counter["query_count"] == 1
    assert captured_repeat[2]["contents"][4]["parts"][0]["functionResponse"]["response"]["error"]["code"] == "DUPLICATE_TOOL_CALL"

    # 3. Maximum tool calls per turn cap.
    with pytest.raises(AIProviderResponseError, match="maximum allowed tool calls"):
        run_tool_calling_completion(
            provider=GeminiProvider(
                api_key=FAKE_GEMINI_SECRET,
                model="gemini-3.5-flash-lite",
                transport=httpx.MockTransport(
                    lambda r: httpx.Response(
                        200,
                        json={
                            "candidates": [
                                {
                                    "content": {
                                        "role": "model",
                                        "parts": [
                                            {"functionCall": {"name": "lookup_topic", "args": {"topic": f"t{i}"}}}
                                            for i in range(4)
                                        ],
                                    },
                                    "finishReason": "STOP",
                                }
                            ]
                        },
                    )
                ),
            ),
            request=AICompletionRequest(messages=[AIChatTurn(role="user", content="Too many")]),
            registry=registry,
            context=ctx,
            max_tool_calls=3,
        )

    # 4. Response-size bound trims oversized list payloads safely without crashing.
    size_captured: list[dict] = []
    size_resps = [
        httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [{"functionCall": {"name": "list_many", "args": {"count": 40}}}],
                        },
                        "finishReason": "STOP",
                    }
                ]
            },
        ),
        httpx.Response(
            200,
            json={"candidates": [{"content": {"role": "model", "parts": [{"text": "Done."}]}, "finishReason": "STOP"}]},
        ),
    ]
    run_tool_calling_completion(
        provider=GeminiProvider(
            api_key=FAKE_GEMINI_SECRET,
            model="gemini-3.5-flash-lite",
            transport=httpx.MockTransport(
                lambda r: (size_captured.append(json.loads(r.content.decode("utf-8"))) or size_resps.pop(0))
            ),
        ),
        request=AICompletionRequest(messages=[AIChatTurn(role="user", content="List many")]),
        registry=registry,
        context=ctx,
        max_tool_response_chars=2500,
    )
    trimmed_resp = size_captured[1]["contents"][2]["parts"][0]["functionResponse"]["response"]
    assert len(json.dumps(trimmed_resp)) <= 2500
    assert trimmed_resp["result"]["truncated"] is True
    assert len(trimmed_resp["result"]["items"]) < 40

    # 5. Execution-loop wall-clock time budget stops runaway multi-round chains.
    def slow_handler(args: _DummyQueryInput, ctx: AIToolExecutionContext) -> dict:
        del args, ctx
        time.sleep(0.15)
        return {"ok": True}

    slow_registry = AIToolRegistry(
        [
            ApprovedAITool(
                name="slow_tool",
                description="Slow read.",
                input_schema=_DummyQueryInput,
                handler=slow_handler,
            )
        ]
    )
    with pytest.raises(AIProviderTimeoutError, match="time limit"):
        run_tool_calling_completion(
            provider=GeminiProvider(
                api_key=FAKE_GEMINI_SECRET,
                model="gemini-3.5-flash-lite",
                transport=httpx.MockTransport(
                    lambda r: httpx.Response(
                        200,
                        json={
                            "candidates": [
                                {
                                    "content": {
                                        "role": "model",
                                        "parts": [{"functionCall": {"name": "slow_tool", "args": {"topic": "a"}}}],
                                    },
                                    "finishReason": "STOP",
                                }
                            ]
                        },
                    )
                ),
            ),
            request=AICompletionRequest(messages=[AIChatTurn(role="user", content="Slow")]),
            registry=slow_registry,
            context=ctx,
            max_execution_seconds=0.05,
        )


def test_checkpoint3_end_to_end_multi_round_single_tool_general_and_partial_failure(
    api_client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Exercise general, single-tool, sequential multi-round, partial-failure, dual-role, and non-tool flows."""
    data = _seed_loop_network(db_session, api_client)
    uog_token = data["uog_token"]
    tash_token = data["tash_token"]
    admin_token = data["admin_token"]
    uog_user: User = data["uog_user"]

    # Super Admin remains strictly excluded.
    assert (
        api_client.post(
            "/api/v1/ai/conversations",
            headers=_auth_header(admin_token),
            json={"title": "Denied"},
        ).status_code
        == 403
    )

    conv_id = api_client.post(
        "/api/v1/ai/conversations",
        headers=_auth_header(uog_token),
        json={"title": "CP3 Grounded Loop"},
    ).json()["id"]

    real_client = httpx.Client

    # A. General coordination question (zero tool calls triggered).
    captured_general: list[dict] = []
    monkeypatch.setattr(
        "app.services.ai._http.httpx.Client",
        lambda **kwargs: real_client(
            timeout=kwargs.get("timeout"),
            transport=httpx.MockTransport(
                lambda r: (
                    captured_general.append(json.loads(r.content.decode("utf-8")))
                    or httpx.Response(
                        200,
                        json={
                            "candidates": [
                                {
                                    "content": {
                                        "role": "model",
                                        "parts": [{"text": "Always confirm clinical stabilization before transfer."}],
                                    },
                                    "finishReason": "STOP",
                                }
                            ]
                        },
                    )
                )
            ),
        ),
    )
    gen_resp = api_client.post(
        f"/api/v1/ai/conversations/{conv_id}/messages",
        headers=_auth_header(uog_token),
        json={"content": "What general steps prepare a patient for inter-hospital transfer?"},
    )
    assert gen_resp.status_code == 201
    assert gen_resp.json()["assistant_message"]["structured_payload"].get("tools_executed") is None
    # Grounding rules present in system_instruction without bloating memory context.
    sys_text = captured_general[0]["system_instruction"]["parts"][0]["text"]
    assert "Call tools only for current Referrix records" in sys_text
    assert "distinguish empty results (total=0) from tool failures" in sys_text
    assert "STALE/UNVERIFIED/DEMO_ONLY/UNKNOWN" in sys_text

    # B. Multi-round sequential DB tool calling:
    # Round 1 -> search_hospital_network -> Round 2 -> get_hospital_resources -> Round 3 -> grounded answer.
    seq_queue = [
        httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [
                                {"functionCall": {"name": "search_hospital_network", "args": {"specialty_query": "Cardiology"}}}
                            ],
                        },
                        "finishReason": "STOP",
                    }
                ]
            },
        ),
        httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [
                                {"functionCall": {"name": "get_hospital_resources", "args": {"hospital_code": "TASH"}}}
                            ],
                        },
                        "finishReason": "STOP",
                    }
                ]
            },
        ),
        httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [
                                {"text": "TASH has Cardiology and VERIFIED Cardiac ICU capacity (2/8 available)."}
                            ],
                        },
                        "finishReason": "STOP",
                    }
                ]
            },
        ),
    ]
    seq_captured: list[dict] = []
    monkeypatch.setattr(
        "app.services.ai._http.httpx.Client",
        lambda **kwargs: real_client(
            timeout=kwargs.get("timeout"),
            transport=httpx.MockTransport(
                lambda r: (seq_captured.append(json.loads(r.content.decode("utf-8"))) or seq_queue.pop(0))
            ),
        ),
    )
    seq_resp = api_client.post(
        f"/api/v1/ai/conversations/{conv_id}/messages",
        headers=_auth_header(uog_token),
        json={"content": "Which hospital has Cardiology and verified Cardiac ICU capacity?"},
    )
    assert seq_resp.status_code == 201
    sp_seq = seq_resp.json()["assistant_message"]["structured_payload"]
    assert sp_seq["tool_rounds"] == 3
    assert sp_seq["tools_executed"] == ["search_hospital_network", "get_hospital_resources"]
    # Round 3 payload preserved Round 1 model/tool AND Round 2 model/tool in chronological order.
    assert [c["role"] for c in seq_captured[2]["contents"][-5:]] == [
        "user",
        "model",
        "user",
        "model",
        "user",
    ]

    # C. Partial failure: 1 valid call (get_my_notifications) + 1 cross-hospital restricted call (get_referral_details on FH referral).
    partial_queue = [
        httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [
                                {"functionCall": {"name": "get_my_notifications", "args": {"unread_only": True}}},
                                {
                                    "functionCall": {
                                        "name": "get_referral_details",
                                        "args": {"referral_code": "REF-2026-CP3-FH-999"},
                                    }
                                },
                            ],
                        },
                        "finishReason": "STOP",
                    }
                ]
            },
        ),
        httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [
                                {
                                    "text": (
                                        "You have 1 unread alert for REF-2026-CP3-001. "
                                        "Details for REF-2026-CP3-FH-999 could not be retrieved within your active assignments."
                                    )
                                }
                            ],
                        },
                        "finishReason": "STOP",
                    }
                ]
            },
        ),
    ]
    partial_captured: list[dict] = []
    monkeypatch.setattr(
        "app.services.ai._http.httpx.Client",
        lambda **kwargs: real_client(
            timeout=kwargs.get("timeout"),
            transport=httpx.MockTransport(
                lambda r: (partial_captured.append(json.loads(r.content.decode("utf-8"))) or partial_queue.pop(0))
            ),
        ),
    )

    with caplog.at_level(logging.INFO):
        part_resp = api_client.post(
            f"/api/v1/ai/conversations/{conv_id}/messages",
            headers=_auth_header(uog_token),
            json={"content": "Show my unread alerts and check REF-2026-CP3-FH-999."},
        )

    assert part_resp.status_code == 201
    sp_part = part_resp.json()["assistant_message"]["structured_payload"]
    assert sp_part["tools_executed"] == ["get_my_notifications"]
    assert sp_part["failed_tools"] == ["get_referral_details"]
    assert sp_part["tool_executions"] == [
        {"tool_name": "get_my_notifications", "status": "ok"},
        {"tool_name": "get_referral_details", "status": "error"},
    ]
    # Ensure notification PHI phone was scrubbed & restricted referral leaked nothing.
    r2_json = json.dumps(partial_captured[1]["contents"][-1])
    assert "+251911223344" not in r2_json
    assert "Restricted Patient" not in r2_json
    assert "Private Name" not in r2_json
    assert "This tool call FAILED" in r2_json

    # D. Receiving Liaison also works end-to-end with single-tool retrieval and zero DB writes.
    tash_conv = api_client.post(
        "/api/v1/ai/conversations",
        headers=_auth_header(tash_token),
        json={"title": "TASH Receiving Lookup"},
    ).json()["id"]
    recv_queue = [
        httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [{"functionCall": {"name": "search_referrals", "args": {"scope": "receiving"}}}],
                        },
                        "finishReason": "STOP",
                    }
                ]
            },
        ),
        httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [{"text": "TASH has 2 incoming referrals (REF-2026-CP3-001 and REF-2026-CP3-FH-999)."}],
                        },
                        "finishReason": "STOP",
                    }
                ]
            },
        ),
    ]
    monkeypatch.setattr(
        "app.services.ai._http.httpx.Client",
        lambda **kwargs: real_client(
            timeout=kwargs.get("timeout"),
            transport=httpx.MockTransport(lambda r: recv_queue.pop(0)),
        ),
    )
    ref_count_before = db_session.scalar(select(func.count(Referral.id)))
    recv_resp = api_client.post(
        f"/api/v1/ai/conversations/{tash_conv}/messages",
        headers=_auth_header(tash_token),
        json={"content": "List incoming referrals at TASH."},
    )
    assert recv_resp.status_code == 201
    assert recv_resp.json()["assistant_message"]["structured_payload"]["tools_executed"] == ["search_referrals"]
    assert db_session.scalar(select(func.count(Referral.id))) == ref_count_before

    # E. Custom non-tool provider compatibility preserved (supports_tool_calling=False).
    class _PlainCustomProvider(AIProviderClient):
        provider_name = "custom_plain"
        model_name = "plain-v1"
        supports_tool_calling = False

        def generate_chat_completion(self, request: AICompletionRequest) -> AICompletionResponse:
            assert request.tools == []
            return AICompletionResponse(
                content="Plain provider compatible response.",
                provider_name=self.provider_name,
                model_name=self.model_name,
                usage=AITokenUsage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
            )

    from app.services.ai_conversation_service import send_message

    plain_res = send_message(
        db_session,
        user=uog_user,
        conversation_id=uuid.UUID(conv_id),
        raw_content="Plain compatibility check",
        ai_provider=_PlainCustomProvider(),
    )
    assert plain_res.assistant_message.content == "Plain provider compatible response."
    assert plain_res.assistant_message.structured_payload is not None
    assert "tools_executed" not in plain_res.assistant_message.structured_payload

    # F. Provider HTTP 504 timeout maps cleanly and logs never leak secrets/PHI.
    monkeypatch.setattr(
        "app.services.ai._http.httpx.Client",
        lambda **kwargs: real_client(
            timeout=kwargs.get("timeout"),
            transport=httpx.MockTransport(
                lambda r: (_ for _ in ()).throw(httpx.ReadTimeout("Simulated read timeout", request=r))
            ),
        ),
    )
    timeout_resp = api_client.post(
        f"/api/v1/ai/conversations/{conv_id}/messages",
        headers=_auth_header(uog_token),
        json={"content": "Trigger timeout."},
    )
    assert timeout_resp.status_code == 504

    audit_rows = list(
        db_session.scalars(
            select(AuditLog).where(
                AuditLog.action == "AI_MESSAGE_EXCHANGED",
                AuditLog.actor_user_id == uog_user.id,
            )
        ).all()
    )
    assert any(
        row.details
        and row.details.get("tools_succeeded_count") == 1
        and row.details.get("tools_failed_count") == 1
        and row.details.get("tool_rounds") == 2
        for row in audit_rows
    )
    logs_blob = "\n".join(rec.getMessage() for rec in caplog.records)
    assert FAKE_GEMINI_SECRET not in logs_blob
    assert TEST_JWT_SECRET not in logs_blob
    assert "Private Name" not in logs_blob


def test_gemini_provider_oversized_function_call_id_and_name_raise_response_error() -> None:
    """Oversized Gemini functionCall ids/names convert ValidationError into AIProviderResponseError."""
    for bad_call in [
        {"id": "call-" + ("x" * 130), "name": "search_referrals", "args": {"limit": 5}},
        {"id": "call-ok", "name": "tool_" + ("n" * 130), "args": {"limit": 5}},
    ]:
        transport = httpx.MockTransport(
            lambda _request, payload=bad_call: httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {"role": "model", "parts": [{"functionCall": payload}]},
                            "finishReason": "STOP",
                        }
                    ]
                },
            )
        )
        provider = GeminiProvider(
            api_key=FAKE_GEMINI_SECRET,
            model="gemini-3.5-flash-lite",
            timeout_seconds=10.0,
            transport=transport,
        )
        with pytest.raises(AIProviderResponseError):
            provider.generate_chat_completion(
                AICompletionRequest(
                    messages=[
                        AIChatTurn(role="system", content="Help liaisons."),
                        AIChatTurn(role="user", content="Find cardiology referrals"),
                    ],
                )
            )


def test_gemini_oversized_function_call_id_and_name_return_controlled_error_not_500(
    api_client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Oversized Gemini functionCall payloads return controlled HTTP 502 instead of 500."""
    seeded = _seed_loop_network(db_session, api_client)
    uog_token = seeded["uog_token"]

    def _malformed_post(*_args, **_kwargs):
        return {
            "candidates": [
                {
                    "content": {
                        "role": "model",
                        "parts": [
                            {
                                "functionCall": {
                                    "id": "fc-" + ("a" * 150),
                                    "name": "get_dashboard_summary",
                                    "args": {},
                                }
                            }
                        ],
                    },
                    "finishReason": "STOP",
                }
            ]
        }

    monkeypatch.setattr("app.services.ai.gemini_provider.post_provider_json", _malformed_post)

    conv_resp = api_client.post(
        "/api/v1/ai/conversations",
        headers=_auth_header(uog_token),
        json={"title": "Malformed tool id safety"},
    )
    assert conv_resp.status_code == 201, conv_resp.text
    conv_id = conv_resp.json()["id"]

    msg_resp = api_client.post(
        f"/api/v1/ai/conversations/{conv_id}/messages",
        headers=_auth_header(uog_token),
        json={"content": "Show my dashboard summary"},
    )
    assert msg_resp.status_code == 502, msg_resp.text
    assert FAKE_GEMINI_SECRET not in msg_resp.text


def test_gemini_http_request_timeout_clamped_to_remaining_execution_budget() -> None:
    """Every Gemini HTTP call clamps httpx read timeout to remaining execution budget."""
    observed_timeouts: list[float] = []
    call_num = 0

    def _handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_num
        call_num += 1
        timeout_ext = request.extensions.get("timeout", {})
        observed_timeouts.append(float(timeout_ext["read"]))
        if call_num == 1:
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "role": "model",
                                "parts": [
                                    {"functionCall": {"id": "c1", "name": "slow_step", "args": {"count": 1}}}
                                ],
                            },
                            "finishReason": "STOP",
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {"role": "model", "parts": [{"text": "Finished within budget."}]},
                        "finishReason": "STOP",
                    }
                ]
            },
        )

    provider = GeminiProvider(
        api_key=FAKE_GEMINI_SECRET,
        model="gemini-3.5-flash-lite",
        timeout_seconds=30.0,
        transport=httpx.MockTransport(_handler),
    )

    def _sleepy_tool(raw_args, _context):
        args = _DummyListInput.model_validate(raw_args)
        time.sleep(0.25)
        return {"count": args.count}

    registry = AIToolRegistry(
        [
            ApprovedAITool(
                name="slow_step",
                description="Short timed step.",
                input_schema=_DummyListInput,
                handler=_sleepy_tool,
            )
        ]
    )

    result = run_tool_calling_completion(
        provider=provider,
        request=AICompletionRequest(
            messages=[
                AIChatTurn(role="system", content="Use tools."),
                AIChatTurn(role="user", content="Run step"),
            ],
            max_tokens=200,
        ),
        registry=registry,
        context=AIToolExecutionContext(
            user_id=uuid.uuid4(),
            hospital_id=None,
            authorized_hospital_ids=frozenset(),
        ),
        max_execution_seconds=0.9,
    )

    assert result.response.content == "Finished within budget."
    assert len(observed_timeouts) == 2
    assert observed_timeouts[0] <= 0.91
    assert observed_timeouts[1] <= 0.7
    assert observed_timeouts[1] < observed_timeouts[0]

    expired_deadline = time.monotonic() - 0.1
    with pytest.raises(AIProviderTimeoutError):
        run_tool_calling_completion(
            provider=provider,
            request=AICompletionRequest(
                messages=[
                    AIChatTurn(role="system", content="Use tools."),
                    AIChatTurn(role="user", content="Expired before start"),
                ],
            ),
            registry=registry,
            context=AIToolExecutionContext(
                user_id=uuid.uuid4(),
                hospital_id=None,
                authorized_hospital_ids=frozenset(),
            ),
            deadline_monotonic=expired_deadline,
        )


def test_context_limit_retry_preserves_shared_execution_deadline(
    api_client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """AIProviderContextLimitError retry reuses the same monotonic deadline and never resets budget."""
    seeded = _seed_loop_network(db_session, api_client)
    uog_token = seeded["uog_token"]

    conv_resp = api_client.post(
        "/api/v1/ai/conversations",
        headers=_auth_header(uog_token),
        json={"title": "Shared deadline retry"},
    )
    assert conv_resp.status_code == 201, conv_resp.text
    conv_id = conv_resp.json()["id"]

    clock = [1000.0]
    monkeypatch.setattr("app.services.ai.tools.time.monotonic", lambda: clock[0])
    monkeypatch.setattr("app.services.ai_conversation_service.time.monotonic", lambda: clock[0])

    # Case A: Remaining budget exists after context compaction -> retry gets clamped remaining timeout.
    call_timeouts: list[float | None] = []

    class _CompactingProvider(AIProviderClient):
        provider_name = "gemini"
        model_name = "gemini-3.5-flash-lite"

        def generate_chat_completion(self, request: AICompletionRequest) -> AICompletionResponse:
            call_timeouts.append(request.timeout_seconds)
            if len(call_timeouts) == 1:
                clock[0] += 40.0
                raise AIProviderContextLimitError("Prompt exceeded window")
            return AICompletionResponse(
                content="Recovered on compacted history.",
                provider_name=self.provider_name,
                model_name=self.model_name,
                finish_reason="STOP",
                usage=AITokenUsage(),
            )

        def generate_structured_output(self, request):
            raise NotImplementedError

    monkeypatch.setattr(
        "app.services.ai_conversation_service.create_ai_provider",
        lambda _settings: _CompactingProvider(),
    )

    ok_resp = api_client.post(
        f"/api/v1/ai/conversations/{conv_id}/messages",
        headers=_auth_header(uog_token),
        json={"content": "Summarize active referrals"},
    )
    assert ok_resp.status_code == 201, ok_resp.text
    assert len(call_timeouts) == 2
    assert call_timeouts[0] == pytest.approx(50.0, abs=0.5)
    assert call_timeouts[1] == pytest.approx(10.0, abs=0.5)

    # Case B: Original shared deadline expires during first attempt -> retry is blocked with HTTP 504.
    clock[0] = 2000.0
    exhausted_calls = 0

    class _ExpiredDuringFirstAttemptProvider(AIProviderClient):
        provider_name = "gemini"
        model_name = "gemini-3.5-flash-lite"

        def generate_chat_completion(self, request: AICompletionRequest) -> AICompletionResponse:
            nonlocal exhausted_calls
            exhausted_calls += 1
            clock[0] += 60.0
            raise AIProviderContextLimitError("Prompt exceeded window")

        def generate_structured_output(self, request):
            raise NotImplementedError

    monkeypatch.setattr(
        "app.services.ai_conversation_service.create_ai_provider",
        lambda _settings: _ExpiredDuringFirstAttemptProvider(),
    )

    timeout_resp = api_client.post(
        f"/api/v1/ai/conversations/{conv_id}/messages",
        headers=_auth_header(uog_token),
        json={"content": "Retry should not reset budget"},
    )
    assert timeout_resp.status_code == 504, timeout_resp.text
    assert exhausted_calls == 1


def test_postgresql_statement_timeout_isolated_savepoint_and_session_recovery(
    api_client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """DB statement timeout cancels slow queries cleanly inside a savepoint and recovers outer txn."""
    initial_timeout = db_session.execute(text("SHOW statement_timeout")).scalar_one()

    with scoped_db_statement_timeout(db_session, timeout_ms=200):
        val = db_session.execute(text("SELECT 42")).scalar_one()
        assert val == 42

    assert db_session.execute(text("SHOW statement_timeout")).scalar_one() == initial_timeout

    with pytest.raises(AIToolExecutionError, match="statement timeout"):
        with scoped_db_statement_timeout(db_session, timeout_ms=40):
            db_session.execute(text("SELECT pg_sleep(0.3)"))

    # Outer session remains healthy, un-aborted, and at original statement_timeout.
    assert db_session.execute(text("SELECT 1")).scalar_one() == 1
    assert db_session.execute(text("SHOW statement_timeout")).scalar_one() == initial_timeout
    assert not db_session.new
    assert not db_session.dirty
    assert not db_session.deleted

    # End-to-end tool loop recovery when a DB tool hits statement_timeout during send_message.
    seeded = _seed_loop_network(db_session, api_client)
    uog_token = seeded["uog_token"]

    conv_resp = api_client.post(
        "/api/v1/ai/conversations",
        headers=_auth_header(uog_token),
        json={"title": "DB timeout recovery"},
    )
    assert conv_resp.status_code == 201, conv_resp.text
    conv_id = conv_resp.json()["id"]

    monkeypatch.setattr("app.services.ai.db_tools.DEFAULT_DB_TOOL_TIMEOUT_MS", 40)

    from app.services.ai import db_tools as db_tools_mod

    orig_dashboard = db_tools_mod._handle_get_dashboard_summary

    def _slow_dashboard(raw_args, context):
        context.db.execute(text("SELECT pg_sleep(0.3)"))
        return orig_dashboard(raw_args, context)

    monkeypatch.setattr(db_tools_mod, "_handle_get_dashboard_summary", _slow_dashboard)

    class _TimeoutThenRecoverProvider(AIProviderClient):
        provider_name = "gemini"
        model_name = "gemini-3.5-flash-lite"
        supports_tool_calling = True

        def __init__(self) -> None:
            self.round = 0

        def generate_chat_completion(self, request: AICompletionRequest) -> AICompletionResponse:
            self.round += 1
            if self.round == 1:
                from app.services.ai.base import AIToolCall

                return AICompletionResponse(
                    content="",
                    provider_name=self.provider_name,
                    model_name=self.model_name,
                    finish_reason="STOP",
                    usage=AITokenUsage(),
                    tool_calls=[
                        AIToolCall(
                            id="call-timeout",
                            provider_call_id="call-timeout",
                            name="get_dashboard_summary",
                            arguments={},
                        )
                    ],
                )
            last_tool_parts = [p for m in request.messages for p in m.tool_results]
            assert len(last_tool_parts) == 1
            assert last_tool_parts[0].response.get("status") == "error"
            assert "timeout" in str(last_tool_parts[0].response.get("error", {}).get("message", "")).lower()
            return AICompletionResponse(
                content="The dashboard query timed out and could not be retrieved right now.",
                provider_name=self.provider_name,
                model_name=self.model_name,
                finish_reason="STOP",
                usage=AITokenUsage(),
            )

        def generate_structured_output(self, request):
            raise NotImplementedError

    monkeypatch.setattr(
        "app.services.ai_conversation_service.create_ai_provider",
        lambda _settings: _TimeoutThenRecoverProvider(),
    )

    msg_resp = api_client.post(
        f"/api/v1/ai/conversations/{conv_id}/messages",
        headers=_auth_header(uog_token),
        json={"content": "Check my dashboard summary"},
    )
    assert msg_resp.status_code == 201, msg_resp.text
    assert "timed out" in msg_resp.json()["assistant_message"]["content"].lower()
    assert not db_session.new
    assert not db_session.dirty
    assert not db_session.deleted
