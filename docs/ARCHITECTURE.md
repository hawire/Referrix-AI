# Referrix AI — System Architecture

## 1. Architectural Overview

Referrix AI uses a modular three-tier architecture designed for strict clinical data governance, role isolation, deterministic workflow state transitions, and auditable AI assistance.

```text
+-------------------------------------------------------------------+
|                   React + TypeScript + Vite UI                    |
|  - Super Admin Console                                            |
|  - Referring Liaison AI Workspace & Referral Tracker              |
|  - Receiving Liaison Intake, Resource Verification & Handover UI  |
+---------------------------------+---------------------------------+
                                  | HTTPS / REST JSON (Axios + JWT)
                                  v
+-------------------------------------------------------------------+
|                   FastAPI Application Layer                       |
|  - Auth & RBAC Middleware (JWT + Role + Hospital Scope)           |
|  - API v1 Routers (Admin, Hospitals, AI Chat, Referrals, Docs)    |
|  - Workflow State Machine (16-stage Referral Lifecycle)           |
|  - Validation & Resource Matching Engine (PostgreSQL-backed)      |
|  - Document Generator & Secure Storage Accessor                   |
|  - OpenAI Orchestrator (Structured Outputs + Function Calling)    |
+----------------+---------------------------------+----------------+
                 | SQLAlchemy ORM / Alembic        | HTTPS (Server-only)
                 v                                 v
+---------------------------------+   +-----------------------------+
|       PostgreSQL Database       |   |         OpenAI API          |
|  - 17 Normalized Domain Tables  |   |  - Structured Extraction    |
|  - Audit Logs & Referral State  |   |  - Tool-Grounded Reasoning  |
+---------------------------------+   +-----------------------------+
```

---

## 2. Core Design Principles

1. **Zero Simulated Intelligence or Mocked Resources:** Every AI turn executes server-side against the OpenAI API using persisted conversation state and database-backed tools. Hospital matching queries registered PostgreSQL records only.
2. **Separation of Catalog vs. Verified Availability:** Seeded demonstration attributes are flagged separately from liaison-verified live operational resources (`verification_status`, `verified_by`, `verified_at`), preventing unverified capacity claims.
3. **Human-in-the-Loop Governance:** The AI assistant can extract data, highlight missing fields, trigger backend validation, draft documents, and rank hospital options, **never** unilaterally submit, accept, reject, or alter clinical approvals.
4. **Canonical Referral Preservation:** Re-routing a rejected or stalled referral to an alternative hospital updates routing/response records while preserving the original `referral_id` and complete historical audit trail.
5. **Hospital-Scoped Access Isolation:** Liaisons only access conversations, drafts, referrals, and documents belonging to their assigned hospital (either as referring source or designated receiving target).

---

## 3. Target Backend Module Layout

```text
backend/app/
├── main.py              # FastAPI lifecycle, CORS, exception handlers, router mount
├── core/
│   ├── config.py        # Environment settings via pydantic-settings
│   ├── security.py      # (Phase 3) Argon2id hashing, JWT encoding/decoding
│   ├── init_super_admin.py # (Phase 3) Secure initial Super Admin CLI
│   └── logging.py       # (Phase 13) Structured request/audit logging
├── db/
│   ├── base.py          # (Phase 2) SQLAlchemy DeclarativeBase & naming conventions
│   ├── session.py       # (Phase 2) Engine & session dependency
│   └── seed.py          # (Phase 2/4) Idempotent 5-hospital network seed
├── models/              # (Phase 2) 17 normalized SQLAlchemy ORM models
├── schemas/             # Pydantic v2 request/response and OpenAI structured schemas
├── api/v1/endpoints/    # Versioned HTTP endpoints per bounded context
├── services/            # Pure business logic:
│   ├── auth_service.py
│   ├── hospital_service.py
│   ├── ai_orchestrator.py
│   ├── extraction_service.py
│   ├── document_service.py
│   ├── matching_service.py
│   ├── referral_workflow_service.py
│   ├── transfer_service.py
│   └── audit_service.py
└── utils/               # Shared validators, file path sanitization, clock helpers
```

---

## 4. Target Frontend Architecture

```text
frontend/src/
├── api/                 # Axios client, interceptors, typed API modules
├── auth/                # (Phase 3) Auth context, token handling, ProtectedRoute
├── components/
│   ├── layout/          # AppShell, RoleNav, StatusBanner
│   ├── common/          # DataTable, StatusBadge, LoadingState, ErrorState, EmptyState
│   ├── admin/           # Hospital, Department, Liaison, Audit views
│   ├── chat/            # Conversational AI thread list, chat pane, structured sidebar
│   └── referrals/       # Document preview, hospital match cards, handover & transfer timeline
├── pages/
│   ├── SystemStatusPage.tsx (Phase 1 shell)
│   ├── LoginPage.tsx
│   ├── admin/...
│   ├── referring/...
│   └── receiving/...
└── types/               # Strict TypeScript domain contracts mirroring backend schemas
```

---

## 5. Normalized PostgreSQL Data Model (Implemented in Phase 2)

17 core normalized entities:
1. `hospitals` — Registered facilities, city/region, level, active flag, demo/operational provenance.
2. `users` — Account credentials, role (`SUPER_ADMIN`, `REFERRING_LIAISON`, `RECEIVING_LIAISON`), `primary_hospital_id`, active flag.
3. `hospital_departments` — Facility departments, optional specialty link, and operational status.
4. `specialties` — Canonical medical specialties catalog.
5. `hospital_resources` — Equipment, ICU/ward capacity, diagnostics, availability status, verification status (`UNVERIFIED`, `DEMO_ONLY`, `VERIFIED`, `STALE`), demo flag, verification timestamps, and verifier user reference.
6. `hospital_liaison_assignments` — Explicit user-to-hospital (`REFERRING` / `RECEIVING`) liaison assignments.
7. `conversations` — Referring liaison AI sessions (`liaison_user_id`, `hospital_id`, title, status).
8. `conversation_messages` — Ordered role/content/tool-call transcripts per conversation.
9. `referral_drafts` — Patient-scoped structured referral payload, missing-field checklist, validation state, linked 1:1 to a conversation.
10. `referrals` — Canonical referral record preserving UUID + unique Referral Code across hospital re-routing, lifecycle stage, source hospital, current target hospital, urgency.
11. `referral_destination_attempts` — Per-hospital routing attempt history, match scores, active-attempt uniqueness constraint.
12. `referral_documents` — Versioned referral document snapshots (JSONB + secure relative storage path outside webroot).
13. `referral_responses` — Per-hospital review log (`ACCEPTED`, `REJECTED`, `ADDITIONAL_INFO_REQUESTED`, `INFO_PROVIDED`, `NOTE`), rationale, responder, verified resource snapshot.
14. `appointments` — Confirmed receiving clinic/admission slot details.
15. `transfers` — Ambulance/transport dispatch, escort details, departure/arrival timestamps, and clinical handover confirmation.
16. `notifications` — User/hospital-targeted workflow alerts and read receipts.
17. `audit_logs` — Immutable event trail (`actor_user_id`, `hospital_id`, `action`, `resource_type`, `resource_id`, details, IP/timestamp).

---

## 6. Referral Lifecycle State Machine

1. `CONVERSATION_STARTED`
2. `INFORMATION_COLLECTION`
3. `INFORMATION_VALIDATION`
4. `REFERRAL_DRAFT`
5. `DOCUMENT_GENERATION`
6. `DOCUMENT_PREVIEW`
7. `HOSPITAL_MATCHING`
8. `LIAISON_CONFIRMATION`
9. `REFERRAL_SUBMITTED`
10. `RECEIVING_HOSPITAL_REVIEW`
11. `ACCEPTED` / `REJECTED` / `ADDITIONAL_INFO_REQUESTED`
12. `ALTERNATIVE_COORDINATION` *(retains original Referral ID and history)*
13. `APPOINTMENT_CONFIRMED`
14. `TRANSFER_COORDINATED`
15. `HANDOVER`
16. `COMPLETED`

---

## 7. AI Agent Design (Phase 6–9 & 11)

- **Primary Interface:** Chat-driven workspace where each conversation isolates a single patient referral context.
- **OpenAI Structured Outputs:** Extracts clinical summary, vital signs, diagnosis/working impression, urgency, required specialty, required equipment/beds, and flags uncertain or missing fields.
- **Backend Function Calling Tools:**
  - `get_referral_draft_state`
  - `validate_and_save_referral_fields`
  - `search_registered_hospitals`
  - `compare_required_vs_verified_resources`
  - `suggest_alternative_hospitals`
  - `generate_referral_document_draft`
- **Guardrails:** Backend enforces schema validation, role authorization, factual grounding (citing verified vs. catalog data explicitly), and blocks autonomous referral approval/submission.

---

## 8. Security Controls

- **Password Storage:** Argon2/bcrypt salted hashing.
- **Authentication:** Signed JWT tokens with expiration and server-side user active-state checks.
- **Authorization:** FastAPI route dependencies verifying role and hospital ownership on every request.
- **Secrets Management:** `.env` files excluded from Git; `OPENAI_API_KEY` strictly server-side.
- **Document Storage:** Generated referral files stored under `backend/storage/` outside static public hosting, served only via authenticated authorization checks.
- **Synthetic Data Policy:** Only synthetic test patient records permitted during development and testing.
