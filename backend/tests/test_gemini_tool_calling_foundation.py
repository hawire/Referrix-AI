"""Phase 4 Checkpoint 1 tests: Secure Gemini tool-calling foundation and allowlist guards."""

from collections.abc import Generator
import json
import logging
import uuid

from fastapi.testclient import TestClient
import httpx
import pytest
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.seed import seed_hospitals
from app.db.session import dispose_engine, init_engine
from app.main import app
from app.models import AuditLog, Hospital, UserRole
from app.services.ai import (
    AIChatTurn,
    AICompletionRequest,
    AIProviderAuthenticationError,
    AIProviderRateLimitError,
    AIProviderResponseError,
    AIProviderTimeoutError,
    AIToolCall,
    AIToolExecutionContext,
    AIToolNotAllowedError,
    AIToolRegistry,
    AIToolValidationError,
    ApprovedAITool,
    GeminiProvider,
    StrictToolInputModel,
    run_tool_calling_completion,
)
from app.services.ai_conversation_service import (
    get_default_ai_tool_registry,
    send_message,
)
from app.services.user_service import create_initial_super_admin

TEST_JWT_SECRET = "test-only-referrix-tool-calling-secret-32chars"
FAKE_GEMINI_SECRET = "AIzaMockToolFoundationSecretNeverLeak12345"


class _SyntheticLookupFilter(StrictToolInputModel):
    keyword: str = Field(min_length=2, max_length=60, description="Non-PHI lookup keyword")
    include_archived: bool = Field(default=False, description="Optional flag")


class _ChecklistInput(StrictToolInputModel):
    specialty: str = Field(min_length=2, max_length=80)
    priority: str | None = Field(default=None, description="Optional triage tier")


class _ChecklistOutput(BaseModel):
    specialty: str
    items: list[str]
    note: str


@pytest.fixture()
def api_client(
    test_database_url: str,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    """Isolated FastAPI TestClient configured for Gemini without modifying .env."""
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


def _make_context(hospital_id: uuid.UUID | None = None) -> AIToolExecutionContext:
    hid = hospital_id or uuid.uuid4()
    return AIToolExecutionContext(
        user_id=uuid.uuid4(),
        hospital_id=hid,
        authorized_hospital_ids=frozenset({hid}),
        conversation_id=uuid.uuid4(),
        secrets_to_redact=(FAKE_GEMINI_SECRET, "super-secret-jwt-value"),
    )


def test_tool_registry_allowlist_validation_and_sanitization() -> None:
    """Verify allowlist enforcement, strict schema validation, read-only guard, and redaction."""
    # Mutating / write tools cannot even be registered.
    with pytest.raises(ValueError, match="read_only=True"):
        ApprovedAITool(
            name="write_record",
            description="Forbidden write tool",
            input_schema=_ChecklistInput,
            handler=lambda args, ctx: {"ok": True},
            read_only=False,
        )

    # Non-snake_case / arbitrary names cannot be registered.
    with pytest.raises(ValueError, match="Invalid AI tool name"):
        ApprovedAITool(
            name="run-shell/cmd",
            description="Invalid name",
            input_schema=_ChecklistInput,
            handler=lambda args, ctx: {"ok": True},
        )

    def checklist_handler(args: _ChecklistInput, ctx: AIToolExecutionContext) -> _ChecklistOutput:
        assert isinstance(args, _ChecklistInput)
        # Deliberately include secrets/JWTs/internal paths to confirm automatic sanitization.
        fake_jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyMSJ9.signature123456"
        return _ChecklistOutput(
            specialty=args.specialty,
            items=["Verify stabilization vitals", "Confirm receiving bed status"],
            note=(
                f"Scope={ctx.hospital_id} key={FAKE_GEMINI_SECRET} jwt={fake_jwt} "
                r"path=C:\Users\SURFACE\secrets\token.txt posix=/app/backend/.env"
            ),
        )

    registry = AIToolRegistry(
        [
            ApprovedAITool(
                name="get_intake_checklist",
                description="Return standardized pre-referral verification checklist for a specialty.",
                input_schema=_ChecklistInput,
                output_schema=_ChecklistOutput,
                handler=checklist_handler,
                read_only=True,
            )
        ]
    )

    # Invalid/unregistered tool names fail closed.
    ctx = _make_context()
    with pytest.raises(AIToolNotAllowedError):
        registry.execute_call(
            AIToolCall(name="execute_sql", arguments={"query": "SELECT * FROM users"}),
            context=ctx,
        )
    with pytest.raises(AIToolNotAllowedError):
        registry.execute_call(
            AIToolCall(name="../../etc/passwd", arguments={}),
            context=ctx,
        )

    # Malformed / extra / missing arguments fail schema validation cleanly.
    with pytest.raises(AIToolValidationError):
        registry.execute_call(
            AIToolCall(name="get_intake_checklist", arguments={"specialty": "Cardiology", "sql": "1=1"}),
            context=ctx,
        )
    with pytest.raises(AIToolValidationError):
        registry.execute_call(
            AIToolCall(name="get_intake_checklist", arguments={"specialty": "X"}),
            context=ctx,
        )

    # Valid call executes and redacts secrets, JWTs, and filesystem paths, wrapped as untrusted data.
    result = registry.execute_call(
        AIToolCall(
            id="call-1",
            name="get_intake_checklist",
            arguments={"specialty": "Cardiology", "priority": "URGENT"},
        ),
        context=ctx,
    )
    assert result.status == "ok"
    assert result.data["specialty"] == "Cardiology"
    assert FAKE_GEMINI_SECRET not in result.data["note"]
    assert "signature123456" not in result.data["note"]
    assert "token.txt" not in result.data["note"]
    assert "/app/backend/.env" not in result.data["note"]
    assert "[REDACTED_PATH]" in result.data["note"]

    envelope = result.to_provider_response_payload()
    assert envelope["data_trust_level"] == "UNTRUSTED_READ_ONLY_DATA"
    assert envelope["source_tool"] == "get_intake_checklist"
    assert envelope["status"] == "ok"


def test_gemini_multi_tool_declaration_parsing_and_roundtrip() -> None:
    """Verify Gemini functionDeclarations, multiple functionCalls, thoughtSignature, and functionResponses."""
    captured_requests: list[dict] = []
    seen_calls: list[str] = []

    registry = AIToolRegistry(
        [
            ApprovedAITool(
                name="lookup_reference_topic",
                description="Return read-only protocol notes for a coordination topic.",
                input_schema=_SyntheticLookupFilter,
                handler=lambda args, ctx: {
                    "topic": args.keyword,
                    "guidance": "Confirm stabilization before departure.",
                    "hospital_scope": str(ctx.hospital_id),
                },
            ),
            ApprovedAITool(
                name="get_intake_checklist",
                description="Return specialty checklist.",
                input_schema=_ChecklistInput,
                handler=lambda args, ctx: {
                    "specialty": args.specialty,
                    "items": ["Recent vital signs", "Summary note"],
                },
            ),
        ]
    )

    responses = [
        # Round 1: Gemini returns an internal thought part + 2 parallel functionCall parts.
        httpx.Response(
            200,
            json={
                "modelVersion": "gemini-3.5-flash-lite",
                "responseId": "resp-round-1",
                "candidates": [
                    {
                        "index": 0,
                        "content": {
                            "role": "model",
                            "parts": [
                                {"thought": True, "text": "Need both topic note and checklist."},
                                {
                                    "functionCall": {
                                        "id": "fc-upstream-1",
                                        "name": "lookup_reference_topic",
                                        "args": {"keyword": "cardiology transfer"},
                                    },
                                    "thoughtSignature": "sig-opaque-1",
                                },
                                {
                                    "functionCall": {
                                        "id": "fc-upstream-2",
                                        "name": "get_intake_checklist",
                                        "args": {"specialty": "Cardiology", "priority": "URGENT"},
                                    }
                                },
                            ],
                        },
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {"promptTokenCount": 55, "candidatesTokenCount": 20, "totalTokenCount": 75},
            },
        ),
        # Round 2: Gemini consumes both functionResponse parts and produces final text.
        httpx.Response(
            200,
            json={
                "modelVersion": "gemini-3.5-flash-lite",
                "responseId": "resp-round-2",
                "candidates": [
                    {
                        "index": 0,
                        "content": {
                            "role": "model",
                            "parts": [
                                {
                                    "text": (
                                        "Advisory checklist ready: confirm stabilization vitals and summary note."
                                    )
                                }
                            ],
                        },
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {"promptTokenCount": 110, "candidatesTokenCount": 18, "totalTokenCount": 128},
            },
        ),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-goog-api-key"] == FAKE_GEMINI_SECRET
        seen_calls.append(str(request.url.path))
        captured_requests.append(json.loads(request.content.decode("utf-8")))
        return responses.pop(0)

    provider = GeminiProvider(
        api_key=FAKE_GEMINI_SECRET,
        model="gemini-3.5-flash-lite",
        transport=httpx.MockTransport(handler),
    )

    run_result = run_tool_calling_completion(
        provider=provider,
        request=AICompletionRequest(
            messages=[
                AIChatTurn(role="system", content="Assist referral liaisons safely."),
                AIChatTurn(role="user", content="What should we verify before urgent cardiology transfer?"),
            ],
            max_tokens=300,
            temperature=0.1,
        ),
        registry=registry,
        context=_make_context(),
    )

    assert run_result.rounds_executed == 2
    assert [r.tool_name for r in run_result.executed_tools] == [
        "lookup_reference_topic",
        "get_intake_checklist",
    ]
    assert run_result.response.content.startswith("Advisory checklist ready:")
    assert len(captured_requests) == 2

    # Round 1 request must declare both allowlisted tools using clean Gemini schema without $defs/$schema.
    decl_names = [d["name"] for d in captured_requests[0]["tools"][0]["functionDeclarations"]]
    assert decl_names == ["get_intake_checklist", "lookup_reference_topic"]
    assert captured_requests[0]["toolConfig"] == {"functionCallingConfig": {"mode": "AUTO"}}
    checklist_params = captured_requests[0]["tools"][0]["functionDeclarations"][0]["parameters"]
    assert "$defs" not in checklist_params
    assert checklist_params["properties"]["priority"]["nullable"] is True

    # Round 2 contents must preserve model functionCall + thoughtSignature and return user functionResponse.
    round2_contents = captured_requests[1]["contents"]
    assert [entry["role"] for entry in round2_contents] == ["user", "model", "user"]
    model_parts = round2_contents[1]["parts"]
    assert model_parts[0]["thoughtSignature"] == "sig-opaque-1"
    assert model_parts[0]["functionCall"]["name"] == "lookup_reference_topic"
    assert model_parts[1]["functionCall"]["name"] == "get_intake_checklist"

    tool_parts = round2_contents[2]["parts"]
    assert len(tool_parts) == 2
    assert tool_parts[0]["functionResponse"]["name"] == "lookup_reference_topic"
    assert tool_parts[0]["functionResponse"]["id"] == "fc-upstream-1"
    assert tool_parts[0]["functionResponse"]["response"]["data_trust_level"] == "UNTRUSTED_READ_ONLY_DATA"
    assert tool_parts[1]["functionResponse"]["name"] == "get_intake_checklist"
    assert tool_parts[1]["functionResponse"]["response"]["result"]["specialty"] == "Cardiology"


def test_gemini_tool_calling_rejects_disallowed_names_malformed_args_and_loops() -> None:
    """Ensure orchestrator and GeminiProvider fail closed on disallowed tools, bad args, and infinite loops."""
    executed_counter = {"count": 0}
    registry = AIToolRegistry(
        [
            ApprovedAITool(
                name="get_intake_checklist",
                description="Return specialty checklist.",
                input_schema=_ChecklistInput,
                handler=lambda args, ctx: (
                    executed_counter.__setitem__("count", executed_counter["count"] + 1)
                    or {"specialty": args.specialty}
                ),
            )
        ]
    )
    ctx = _make_context()
    req = AICompletionRequest(messages=[AIChatTurn(role="user", content="Check.")])

    # 1. Disallowed tool requested by Gemini -> fails closed, never executes handler.
    bad_tool_provider = GeminiProvider(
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
                                    {"functionCall": {"name": "execute_sql", "args": {"sql": "DROP TABLE users"}}}
                                ],
                            },
                            "finishReason": "STOP",
                        }
                    ]
                },
            )
        ),
    )
    with pytest.raises(AIProviderResponseError, match="not in the allowlist"):
        run_tool_calling_completion(provider=bad_tool_provider, request=req, registry=registry, context=ctx)
    assert executed_counter["count"] == 0

    # 2. Malformed schema arguments -> fails closed before handler runs.
    bad_args_provider = GeminiProvider(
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
                                    {
                                        "functionCall": {
                                            "name": "get_intake_checklist",
                                            "args": {"specialty": "Cardiology", "injected_param": True},
                                        }
                                    }
                                ],
                            },
                            "finishReason": "STOP",
                        }
                    ]
                },
            )
        ),
    )
    with pytest.raises(AIProviderResponseError, match="unexpected argument"):
        run_tool_calling_completion(provider=bad_args_provider, request=req, registry=registry, context=ctx)
    assert executed_counter["count"] == 0

    # 3. Non-object functionCall.args or MALFORMED_FUNCTION_CALL finishReason -> AIProviderResponseError.
    non_dict_provider = GeminiProvider(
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
                                "parts": [{"functionCall": {"name": "get_intake_checklist", "args": ["bad"]}}],
                            },
                            "finishReason": "STOP",
                        }
                    ]
                },
            )
        ),
    )
    with pytest.raises(AIProviderResponseError, match="malformed function call arguments"):
        non_dict_provider.generate_chat_completion(req)

    malformed_finish_provider = GeminiProvider(
        api_key=FAKE_GEMINI_SECRET,
        model="gemini-3.5-flash-lite",
        transport=httpx.MockTransport(
            lambda r: httpx.Response(
                200,
                json={"candidates": [{"content": {"role": "model", "parts": []}, "finishReason": "MALFORMED_FUNCTION_CALL"}]},
            )
        ),
    )
    with pytest.raises(AIProviderResponseError, match="malformed tool call"):
        malformed_finish_provider.generate_chat_completion(req)

    # 4. Bounded round cap stops infinite tool loops cleanly.
    loop_provider = GeminiProvider(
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
                                "parts": [{"functionCall": {"name": "get_intake_checklist", "args": {"specialty": "Neurology"}}}],
                            },
                            "finishReason": "STOP",
                        }
                    ]
                },
            )
        ),
    )
    with pytest.raises(AIProviderResponseError, match="maximum allowed tool-calling rounds"):
        run_tool_calling_completion(
            provider=loop_provider,
            request=req,
            registry=registry,
            context=ctx,
            max_rounds=2,
        )


def test_gemini_tool_calling_timeouts_rate_limits_and_auth_errors() -> None:
    """Ensure provider timeouts, HTTP 429 rate limits, and 401/403 auth failures propagate safely."""
    registry = AIToolRegistry(
        [
            ApprovedAITool(
                name="get_intake_checklist",
                description="Checklist.",
                input_schema=_ChecklistInput,
                handler=lambda args, ctx: {"specialty": args.specialty},
            )
        ]
    )
    req = AICompletionRequest(messages=[AIChatTurn(role="user", content="Help")])
    ctx = _make_context()

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Simulated Gemini timeout", request=request)

    with pytest.raises(AIProviderTimeoutError):
        run_tool_calling_completion(
            provider=GeminiProvider(
                api_key=FAKE_GEMINI_SECRET,
                model="gemini-3.5-flash-lite",
                transport=httpx.MockTransport(timeout_handler),
            ),
            request=req,
            registry=registry,
            context=ctx,
        )

    with pytest.raises(AIProviderRateLimitError) as rate_exc:
        run_tool_calling_completion(
            provider=GeminiProvider(
                api_key=FAKE_GEMINI_SECRET,
                model="gemini-3.5-flash-lite",
                transport=httpx.MockTransport(
                    lambda r: httpx.Response(
                        429,
                        headers={"Retry-After": "12"},
                        json={"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "Quota throttled"}},
                    )
                ),
            ),
            request=req,
            registry=registry,
            context=ctx,
        )
    assert rate_exc.value.retry_after_seconds == 12

    with pytest.raises(AIProviderAuthenticationError) as auth_exc:
        run_tool_calling_completion(
            provider=GeminiProvider(
                api_key=FAKE_GEMINI_SECRET,
                model="gemini-3.5-flash-lite",
                transport=httpx.MockTransport(
                    lambda r: httpx.Response(
                        403,
                        json={"error": {"code": 403, "status": "PERMISSION_DENIED", "message": f"Denied {FAKE_GEMINI_SECRET}"}},
                    )
                ),
            ),
            request=req,
            registry=registry,
            context=ctx,
        )
    assert FAKE_GEMINI_SECRET not in str(auth_exc.value)


def test_checkpoint1_non_tool_conversations_roles_and_super_admin_exclusion(
    api_client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify ordinary non-tool AI turns work for both liaison roles with default DB registry active and Super Admin excluded."""
    default_registry = get_default_ai_tool_registry()
    assert not default_registry.is_empty
    assert "get_dashboard_summary" in default_registry.tool_names

    seed_hospitals(db_session)
    create_initial_super_admin(
        db_session,
        email="cp1.admin@referrix-health.org",
        full_name="Checkpoint One Admin",
        password="AdminStrongPass!2026",
    )
    db_session.commit()
    admin_token = _login(api_client, "cp1.admin@referrix-health.org", "AdminStrongPass!2026")
    tash = db_session.scalar(select(Hospital).where(Hospital.code == "TASH"))
    assert tash is not None

    # Super Admin remains excluded from AI status and conversation endpoints.
    assert api_client.get("/api/v1/ai/status", headers=_auth_header(admin_token)).status_code == 403
    assert (
        api_client.post(
            "/api/v1/ai/conversations",
            headers=_auth_header(admin_token),
            json={"title": "Blocked Admin Thread"},
        ).status_code
        == 403
    )

    tokens_by_role: dict[str, str] = {}
    for role in (UserRole.REFERRING_LIAISON, UserRole.RECEIVING_LIAISON):
        email = f"cp1.{role.value.lower()}@referrix-health.org"
        create_resp = api_client.post(
            "/api/v1/admin/users",
            headers=_auth_header(admin_token),
            json={
                "email": email,
                "full_name": f"CP1 {role.value}",
                "password": "LiaisonPass!2026",
                "role": role.value,
                "primary_hospital_id": str(tash.id),
            },
        )
        assert create_resp.status_code == 201, create_resp.text
        tokens_by_role[role.value] = _login(api_client, email, "LiaisonPass!2026")

    captured_bodies: list[dict] = []
    real_client = httpx.Client
    monkeypatch.setattr(
        "app.services.ai._http.httpx.Client",
        lambda **kwargs: real_client(
            timeout=kwargs.get("timeout"),
            transport=kwargs.get("transport")
            or httpx.MockTransport(
                lambda r: (
                    captured_bodies.append(json.loads(r.content.decode("utf-8")))
                    or httpx.Response(
                        200,
                        json={
                            "modelVersion": "gemini-3.5-flash-lite",
                            "candidates": [
                                {"content": {"parts": [{"text": "Standard non-tool advisory response."}]}, "finishReason": "STOP"}
                            ],
                        },
                    )
                )
            ),
        ),
    )

    # Both referring and receiving liaisons can run standard non-tool Gemini conversations (no tools payload sent).
    for role_key, token in tokens_by_role.items():
        conv_resp = api_client.post(
            "/api/v1/ai/conversations",
            headers=_auth_header(token),
            json={"title": f"Thread {role_key}"},
        )
        assert conv_resp.status_code == 201
        conv_id = conv_resp.json()["id"]
        msg_resp = api_client.post(
            f"/api/v1/ai/conversations/{conv_id}/messages",
            headers=_auth_header(token),
            json={"content": "Summarize non-PHI preparation reminders."},
        )
        assert msg_resp.status_code == 201, msg_resp.text
        assert msg_resp.json()["assistant_message"]["content"] == "Standard non-tool advisory response."

    assert len(captured_bodies) == 2
    for body in captured_bodies:
        decl_names = [d["name"] for d in body["tools"][0]["functionDeclarations"]]
        assert "get_dashboard_summary" in decl_names
        assert "search_referrals" in decl_names

    # Also verify send_message cleanly executes an explicit approved read-only tool registry end-to-end.
    from app.models import Conversation, User  # local import after DB test setup

    ref_user = db_session.scalar(
        select(User).where(User.email == "cp1.referring_liaison@referrix-health.org")
    )
    assert ref_user is not None
    ref_conv = db_session.scalar(
        select(Conversation).where(Conversation.liaison_user_id == ref_user.id)
    )
    assert ref_conv is not None

    round_queue = [
        {
            "candidates": [
                {
                    "content": {
                        "role": "model",
                        "parts": [
                            {"functionCall": {"name": "get_intake_checklist", "args": {"specialty": "Cardiology"}}}
                        ],
                    },
                    "finishReason": "STOP",
                }
            ]
        },
        {
            "candidates": [
                {
                    "content": {
                        "role": "model",
                        "parts": [{"text": "Tool-assisted advisory reply ready."}],
                    },
                    "finishReason": "STOP",
                }
            ]
        },
    ]
    mock_provider = GeminiProvider(
        api_key=FAKE_GEMINI_SECRET,
        model="gemini-3.5-flash-lite",
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=round_queue.pop(0))),
    )
    custom_registry = AIToolRegistry(
        [
            ApprovedAITool(
                name="get_intake_checklist",
                description="Checklist.",
                input_schema=_ChecklistInput,
                handler=lambda args, ctx: {"specialty": args.specialty, "items": ["Check vitals"]},
            )
        ]
    )

    with caplog.at_level(logging.INFO):
        turn_resp = send_message(
            db_session,
            user=ref_user,
            conversation_id=ref_conv.id,
            raw_content="Prepare cardiology referral verification steps.",
            ai_provider=mock_provider,
            tool_registry=custom_registry,
        )

    assert turn_resp.assistant_message.content == "Tool-assisted advisory reply ready."
    assert turn_resp.assistant_message.structured_payload is not None
    assert turn_resp.assistant_message.structured_payload["tools_executed"] == ["get_intake_checklist"]
    assert turn_resp.assistant_message.structured_payload["tool_rounds"] == 2
    audit_rows = list(
        db_session.scalars(
            select(AuditLog).where(
                AuditLog.action == "AI_MESSAGE_EXCHANGED",
                AuditLog.actor_user_id == ref_user.id,
            )
        ).all()
    )
    assert len(audit_rows) == 2
    assert sorted(row.details["tools_executed_count"] for row in audit_rows if row.details) == [0, 1]
    log_text = "\n".join(rec.getMessage() for rec in caplog.records)
    assert FAKE_GEMINI_SECRET not in log_text
