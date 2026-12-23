"""Read-only, strictly authorized PostgreSQL retrieval tools for Gemini AI assistant."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, datetime, time, timezone
from typing import Any, Literal
import uuid

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.models.conversation import ReferralDraft
from app.models.enums import (
    DraftExtractionStatus,
    ReferralStatus,
    ResourceAvailabilityStatus,
    ResourceType,
    UrgencyLevel,
    VerificationStatus,
)
from app.models.governance import Notification
from app.models.hospital import Hospital, HospitalDepartment, HospitalResource, Specialty
from app.models.referral import Referral
from app.models.user import User
from app.services.ai.base import AIToolExecutionError
from app.services.ai.privacy import redact_identifying_free_text
from app.services.ai.tools import (
    AIToolExecutionContext,
    AIToolRegistry,
    ApprovedAITool,
    StrictToolInputModel,
)
from app.services.extraction_service import (
    ExtractionAccessDeniedError,
    list_referral_drafts,
)
from app.services.hospital_resource_service import serialize_hospital_resource
from app.services.hospital_scope_service import (
    LiaisonScopeForbiddenError,
    ensure_liaison_user,
    list_active_liaison_hospital_ids,
    resolve_authorized_hospital_scope,
)
from app.services.liaison_dashboard_service import (
    get_receiving_dashboard,
    get_referring_dashboard,
)
from app.services.notification_service import get_notification_channel_statuses
from app.services.referral_workflow_service import (
    ReferralAccessDeniedError,
    ReferralNotFoundError,
    get_referral_detail,
)


_SAFE_RESOURCE_SNAPSHOT_KEYS = frozenset(
    {
        "resource_id",
        "hospital_id",
        "resource_type",
        "name",
        "code",
        "availability_status",
        "verification_status",
        "available_capacity",
        "total_capacity",
        "unit",
        "verified_at",
        "is_verified",
        "is_stale",
        "is_demo_data",
    }
)


def _sanitize_resource_snapshot(snapshot: dict[str, Any] | None) -> dict[str, Any] | None:
    """Keep only structural non-free-text resource metadata from verified_resources_snapshot."""
    if not isinstance(snapshot, dict):
        return None
    out: dict[str, Any] = {}
    for key, val in snapshot.items():
        if key in _SAFE_RESOURCE_SNAPSHOT_KEYS:
            out[key] = val
        elif key == "resources" and isinstance(val, list):
            out[key] = [
                {rk: rv for rk, rv in item.items() if rk in _SAFE_RESOURCE_SNAPSHOT_KEYS}
                for item in val[:20]
                if isinstance(item, dict)
            ]
    return out or None


def _preview_text(value: str | None, max_len: int = 240) -> str | None:
    return redact_identifying_free_text(value, max_len=max_len)


def _escape_ilike(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _require_db_and_user(
    context: AIToolExecutionContext,
) -> tuple[Session, User, set[uuid.UUID]]:
    """Verify server-supplied DB session, authenticated liaison user, and active hospitals."""
    if context.db is None or context.user is None:
        raise AIToolExecutionError(
            "Database context is unavailable for AI tool execution."
        )
    if context.user.id != context.user_id or not context.user.is_active:
        raise AIToolExecutionError(
            "Authenticated user context mismatch or inactive account."
        )
    try:
        ensure_liaison_user(context.user)
    except LiaisonScopeForbiddenError as exc:
        raise AIToolExecutionError(
            "Only authorized hospital liaisons may access clinical referral tools."
        ) from exc

    active_hospital_ids = list_active_liaison_hospital_ids(context.db, user=context.user)
    if not active_hospital_ids:
        raise AIToolExecutionError(
            "Access denied: no active hospital assignment is configured for your account."
        )
    return context.db, context.user, active_hospital_ids


def _resolve_target_hospital(
    db: Session,
    *,
    user: User,
    context: AIToolExecutionContext,
    requested_hospital_id: uuid.UUID | None,
) -> Hospital:
    target_id = requested_hospital_id or context.hospital_id
    try:
        selected_hospital, _ = resolve_authorized_hospital_scope(
            db,
            user=user,
            requested_hospital_id=target_id,
        )
        return selected_hospital
    except LiaisonScopeForbiddenError as exc:
        raise AIToolExecutionError(
            "Selected hospital is unavailable or outside your active hospital assignments."
        ) from exc


def _effective_verification_state(
    *,
    raw_status: VerificationStatus,
    is_verified: bool,
    is_stale: bool,
    is_demo_data: bool,
) -> Literal["VERIFIED", "UNVERIFIED", "DEMO_ONLY", "STALE"]:
    if raw_status == VerificationStatus.DEMO_ONLY or is_demo_data:
        return "DEMO_ONLY"
    if raw_status == VerificationStatus.STALE or is_stale:
        return "STALE"
    if raw_status == VerificationStatus.VERIFIED and is_verified:
        return "VERIFIED"
    return "UNVERIFIED"


def _verification_advisory(
    state: Literal["VERIFIED", "UNVERIFIED", "DEMO_ONLY", "STALE"],
    availability_status: ResourceAvailabilityStatus,
) -> str:
    if state == "DEMO_ONLY":
        return "DEMO_ONLY: sample seed record; do not treat as live operational hospital capacity."
    if state == "STALE":
        return "STALE: verification exceeded the 72-hour freshness window; re-confirm with hospital."
    if state == "UNVERIFIED":
        return "UNVERIFIED: hospital capacity not yet verified by an authorized liaison."
    if availability_status == ResourceAvailabilityStatus.UNKNOWN:
        return "VERIFIED record metadata only; live availability status is UNKNOWN."
    return "VERIFIED within freshness window."


# ---------------------------------------------------------------------------
# 1. Dashboard Summary Tool
# ---------------------------------------------------------------------------


class DashboardSummaryToolInput(StrictToolInputModel):
    scope: Literal["both", "referring", "receiving"] = Field(
        default="both",
        description="Operational perspective to summarize: referring, receiving, or both.",
    )
    hospital_id: uuid.UUID | None = Field(
        default=None,
        description="Optional active assigned hospital UUID. Defaults to conversation hospital.",
    )
    recent_limit: int = Field(default=5, ge=1, le=20)


def _serialize_dashboard_activity_item(item: Any) -> dict[str, Any]:
    counterpart = item.counterpart_hospital
    return {
        "referral_id": str(item.id),
        "referral_code": item.referral_code,
        "status": item.status.value,
        "urgency_level": item.urgency_level.value,
        "counterpart_hospital_code": counterpart.code if counterpart else None,
        "counterpart_hospital_name": counterpart.name if counterpart else None,
        "required_specialty_name": item.required_specialty_name,
        "updated_at": item.updated_at.isoformat(),
    }


def _handle_get_dashboard_summary(
    raw_args: BaseModel,
    context: AIToolExecutionContext,
) -> dict[str, Any]:
    args = DashboardSummaryToolInput.model_validate(raw_args)
    db, user, _ = _require_db_and_user(context)
    selected_hospital = _resolve_target_hospital(
        db, user=user, context=context, requested_hospital_id=args.hospital_id
    )

    result: dict[str, Any] = {
        "hospital": {
            "id": str(selected_hospital.id),
            "code": selected_hospital.code,
            "name": selected_hospital.name,
            "city": selected_hospital.city,
        },
        "scope": args.scope,
    }

    if args.scope in {"both", "referring"}:
        ref_dash = get_referring_dashboard(
            db,
            user=user,
            requested_hospital_id=selected_hospital.id,
            recent_limit=args.recent_limit,
        )
        result["referring_summary"] = {
            "stats": ref_dash.stats.model_dump(mode="json"),
            "pending_actions_count": ref_dash.stats.pending_referrals,
            "status_distribution": [s.model_dump(mode="json") for s in ref_dash.status_distribution],
            "recent_activity": [
                _serialize_dashboard_activity_item(item) for item in ref_dash.recent_activity
            ],
            "referral_data_available": ref_dash.referral_data_available,
            "availability_notice": ref_dash.availability_notice,
        }

    if args.scope in {"both", "receiving"}:
        recv_dash = get_receiving_dashboard(
            db,
            user=user,
            requested_hospital_id=selected_hospital.id,
            recent_limit=args.recent_limit,
        )
        result["receiving_summary"] = {
            "stats": recv_dash.stats.model_dump(mode="json"),
            "pending_actions_count": recv_dash.stats.pending_incoming_referrals,
            "status_distribution": [s.model_dump(mode="json") for s in recv_dash.status_distribution],
            "recent_activity": [
                _serialize_dashboard_activity_item(item) for item in recv_dash.recent_activity
            ],
            "referral_data_available": recv_dash.referral_data_available,
            "availability_notice": recv_dash.availability_notice,
        }

    return result


# ---------------------------------------------------------------------------
# 2. Referral Search Tool
# ---------------------------------------------------------------------------


class ReferralSearchToolInput(StrictToolInputModel):
    scope: Literal["both", "referring", "receiving"] = Field(
        default="both",
        description="Search outgoing (referring), incoming (receiving), or both scopes.",
    )
    hospital_id: uuid.UUID | None = Field(
        default=None,
        description="Optional assigned active hospital UUID. Defaults to conversation hospital.",
    )
    referral_code: str | None = Field(default=None, max_length=40)
    query: str | None = Field(default=None, max_length=100)
    status: ReferralStatus | None = None
    urgency_level: UrgencyLevel | None = None
    submitted_after: date | None = Field(
        default=None, description="Inclusive start date (YYYY-MM-DD)."
    )
    submitted_before: date | None = Field(
        default=None, description="Inclusive end date (YYYY-MM-DD)."
    )
    limit: int = Field(default=10, ge=1, le=25)
    offset: int = Field(default=0, ge=0, le=500)

    @model_validator(mode="after")
    def _validate_dates(self) -> "ReferralSearchToolInput":
        if (
            self.submitted_after is not None
            and self.submitted_before is not None
            and self.submitted_after > self.submitted_before
        ):
            raise ValueError("submitted_after must be on or before submitted_before.")
        return self


def _handle_search_referrals(
    raw_args: BaseModel,
    context: AIToolExecutionContext,
) -> dict[str, Any]:
    args = ReferralSearchToolInput.model_validate(raw_args)
    db, user, _ = _require_db_and_user(context)
    selected_hospital = _resolve_target_hospital(
        db, user=user, context=context, requested_hospital_id=args.hospital_id
    )

    if args.scope == "referring":
        scope_cond = Referral.referring_hospital_id == selected_hospital.id
    elif args.scope == "receiving":
        scope_cond = and_(
            Referral.current_receiving_hospital_id == selected_hospital.id,
            Referral.status != ReferralStatus.REFERRAL_DRAFT,
        )
    else:
        scope_cond = or_(
            Referral.referring_hospital_id == selected_hospital.id,
            and_(
                Referral.current_receiving_hospital_id == selected_hospital.id,
                Referral.status != ReferralStatus.REFERRAL_DRAFT,
            ),
        )

    conditions: list[Any] = [scope_cond]
    if args.referral_code and args.referral_code.strip():
        escaped = _escape_ilike(args.referral_code.strip())
        conditions.append(Referral.referral_code.ilike(f"%{escaped}%", escape="\\"))
    if args.query and args.query.strip():
        escaped_q = _escape_ilike(args.query.strip())
        pattern = f"%{escaped_q}%"
        conditions.append(
            or_(
                Referral.referral_code.ilike(pattern, escape="\\"),
                Referral.required_specialty.has(
                    or_(
                        Specialty.name.ilike(pattern, escape="\\"),
                        Specialty.code.ilike(pattern, escape="\\"),
                    )
                ),
                Referral.referring_hospital.has(
                    or_(
                        Hospital.name.ilike(pattern, escape="\\"),
                        Hospital.code.ilike(pattern, escape="\\"),
                    )
                ),
                Referral.current_receiving_hospital.has(
                    or_(
                        Hospital.name.ilike(pattern, escape="\\"),
                        Hospital.code.ilike(pattern, escape="\\"),
                    )
                ),
            )
        )
    if args.status is not None:
        conditions.append(Referral.status == args.status)
    if args.urgency_level is not None:
        conditions.append(Referral.urgency_level == args.urgency_level)

    activity_ts = func.coalesce(Referral.submitted_at, Referral.created_at)
    if args.submitted_after is not None:
        conditions.append(
            activity_ts >= datetime.combine(args.submitted_after, time.min, tzinfo=timezone.utc)
        )
    if args.submitted_before is not None:
        conditions.append(
            activity_ts <= datetime.combine(args.submitted_before, time.max, tzinfo=timezone.utc)
        )

    total = int(db.scalar(select(func.count(Referral.id)).where(*conditions)) or 0)
    rows = list(
        db.scalars(
            select(Referral)
            .options(
                selectinload(Referral.referring_hospital),
                selectinload(Referral.current_receiving_hospital),
                selectinload(Referral.required_specialty),
            )
            .where(*conditions)
            .order_by(Referral.updated_at.desc(), Referral.created_at.desc())
            .offset(args.offset)
            .limit(args.limit)
        ).all()
    )

    items: list[dict[str, Any]] = []
    for ref in rows:
        is_ref = ref.referring_hospital_id == selected_hospital.id
        is_recv = (
            ref.current_receiving_hospital_id == selected_hospital.id
            and ref.status != ReferralStatus.REFERRAL_DRAFT
        )
        direction = "both" if (is_ref and is_recv) else ("referring" if is_ref else "receiving")
        items.append(
            {
                "id": str(ref.id),
                "referral_code": ref.referral_code,
                "direction": direction,
                "status": ref.status.value,
                "urgency_level": ref.urgency_level.value,
                "clinical_narrative_omitted": True,
                "referring_hospital_code": ref.referring_hospital.code if ref.referring_hospital else None,
                "referring_hospital_name": ref.referring_hospital.name if ref.referring_hospital else None,
                "receiving_hospital_code": (
                    ref.current_receiving_hospital.code if ref.current_receiving_hospital else None
                ),
                "receiving_hospital_name": (
                    ref.current_receiving_hospital.name if ref.current_receiving_hospital else None
                ),
                "required_specialty_name": (
                    ref.required_specialty.name if ref.required_specialty else None
                ),
                "submitted_at": ref.submitted_at.isoformat() if ref.submitted_at else None,
                "updated_at": ref.updated_at.isoformat(),
            }
        )

    return {
        "hospital_code": selected_hospital.code,
        "scope": args.scope,
        "total": total,
        "limit": args.limit,
        "offset": args.offset,
        "has_more": (args.offset + len(items)) < total,
        "items": items,
    }


# ---------------------------------------------------------------------------
# 3. Referral Details Tool
# ---------------------------------------------------------------------------


class ReferralDetailsToolInput(StrictToolInputModel):
    referral_id: uuid.UUID | None = None
    referral_code: str | None = Field(default=None, min_length=3, max_length=40)

    @model_validator(mode="after")
    def _require_identifier(self) -> "ReferralDetailsToolInput":
        if self.referral_id is None and not (self.referral_code and self.referral_code.strip()):
            raise ValueError("Provide either referral_id or referral_code.")
        return self


def _handle_get_referral_details(
    raw_args: BaseModel,
    context: AIToolExecutionContext,
) -> dict[str, Any]:
    args = ReferralDetailsToolInput.model_validate(raw_args)
    db, user, active_hospital_ids = _require_db_and_user(context)

    denied_or_missing_msg = (
        "Referral record was not found or is not accessible within your active hospital assignments."
    )

    target_id = args.referral_id
    if target_id is None and args.referral_code:
        target_id = db.scalar(
            select(Referral.id).where(
                func.upper(Referral.referral_code) == args.referral_code.strip().upper()
            )
        )
        if target_id is None:
            raise AIToolExecutionError(denied_or_missing_msg)

    assert target_id is not None
    try:
        detail = get_referral_detail(db, user=user, referral_id=target_id)
    except (ReferralNotFoundError, ReferralAccessDeniedError) as exc:
        raise AIToolExecutionError(denied_or_missing_msg) from exc

    is_referring_side = detail.referring_hospital.id in active_hospital_ids
    is_receiving_side = (
        detail.current_receiving_hospital is not None
        and detail.current_receiving_hospital.id in active_hospital_ids
        and detail.status != ReferralStatus.REFERRAL_DRAFT
    )

    return {
        "id": str(detail.id),
        "referral_code": detail.referral_code,
        "status": detail.status.value,
        "urgency_level": detail.urgency_level.value,
        "direction_for_caller": (
            "both"
            if (is_referring_side and is_receiving_side)
            else ("referring" if is_referring_side else "receiving")
        ),
        "referring_hospital": {
            "id": str(detail.referring_hospital.id),
            "code": detail.referring_hospital.code,
            "name": detail.referring_hospital.name,
            "city": detail.referring_hospital.city,
        },
        "current_receiving_hospital": (
            {
                "id": str(detail.current_receiving_hospital.id),
                "code": detail.current_receiving_hospital.code,
                "name": detail.current_receiving_hospital.name,
                "city": detail.current_receiving_hospital.city,
            }
            if detail.current_receiving_hospital
            else None
        ),
        "required_specialty_name": detail.required_specialty_name,
        "submitted_at": detail.submitted_at.isoformat() if detail.submitted_at else None,
        "completed_at": detail.completed_at.isoformat() if detail.completed_at else None,
        "clinical_narrative_omitted": True,
        "deidentification_notice": (
            "Direct patient identifiers and unconstrained clinical/instruction prose fields "
            "(clinical_summary, decision reasons, appointment instructions) are omitted from AI context."
        ),
        "allowed_next_actions": list(detail.allowed_next_actions),
        "destination_attempts": [
            {
                "attempt_number": att.attempt_number,
                "receiving_hospital_code": att.receiving_hospital_code,
                "receiving_hospital_name": att.receiving_hospital_name,
                "status": att.status.value,
                "is_active_attempt": att.is_active_attempt,
                "submitted_at": att.submitted_at.isoformat() if att.submitted_at else None,
                "decided_at": att.decided_at.isoformat() if att.decided_at else None,
            }
            for att in detail.destination_attempts[:10]
        ],
        "responses": [
            {
                "hospital_code": resp.hospital_code,
                "hospital_name": resp.hospital_name,
                "decision": resp.decision.value,
                "responded_at": resp.responded_at.isoformat(),
                "verified_resources_snapshot": _sanitize_resource_snapshot(
                    resp.verified_resources_snapshot
                ),
            }
            for resp in detail.responses[:10]
        ],
        "appointments": [
            {
                "id": str(appt.id),
                "hospital_code": appt.hospital_code,
                "department_name": appt.department_name,
                "status": appt.status.value,
                "scheduled_start": appt.scheduled_start.isoformat(),
                "scheduled_end": appt.scheduled_end.isoformat() if appt.scheduled_end else None,
            }
            for appt in detail.appointments[:10]
        ],
        "transfers": [
            {
                "id": str(tr.id),
                "status": tr.status.value,
                "transport_mode": tr.transport_mode,
                "from_hospital_code": tr.from_hospital_code,
                "to_hospital_code": tr.to_hospital_code,
                "dispatched_at": tr.dispatched_at.isoformat() if tr.dispatched_at else None,
                "arrived_at": tr.arrived_at.isoformat() if tr.arrived_at else None,
                "handover_completed_at": (
                    tr.handover_completed_at.isoformat() if tr.handover_completed_at else None
                ),
            }
            for tr in detail.transfers[:5]
        ],
        "timeline": [
            {
                "action": ev.action,
                "outcome": ev.outcome,
                "hospital_code": ev.hospital_code,
                "created_at": ev.created_at.isoformat(),
            }
            for ev in detail.timeline[:15]
        ],
        "updated_at": detail.updated_at.isoformat(),
    }


# ---------------------------------------------------------------------------
# 4. Referral Drafts Tool (Owner-only + Active Hospital Scope, Pure Read-Only)
# ---------------------------------------------------------------------------


class ReferralDraftsToolInput(StrictToolInputModel):
    draft_id: uuid.UUID | None = None
    hospital_id: uuid.UUID | None = None
    extraction_status: DraftExtractionStatus | None = None
    urgency_level: UrgencyLevel | None = None
    is_validated: bool | None = None
    limit: int = Field(default=10, ge=1, le=25)
    offset: int = Field(default=0, ge=0, le=500)


def _handle_get_my_referral_drafts(
    raw_args: BaseModel,
    context: AIToolExecutionContext,
) -> dict[str, Any]:
    args = ReferralDraftsToolInput.model_validate(raw_args)
    db, user, active_hospital_ids = _require_db_and_user(context)

    if args.draft_id is not None:
        draft = db.scalar(
            select(ReferralDraft)
            .options(
                selectinload(ReferralDraft.referring_hospital),
                selectinload(ReferralDraft.required_specialty),
                selectinload(ReferralDraft.conversation),
            )
            .where(ReferralDraft.id == args.draft_id)
        )
        denied_msg = "Referral draft was not found or is not accessible to your account."
        if (
            draft is None
            or draft.created_by_user_id != user.id
            or draft.referring_hospital_id not in active_hospital_ids
            or (draft.conversation is not None and draft.conversation.liaison_user_id != user.id)
        ):
            raise AIToolExecutionError(denied_msg)

        raw_conflicts = draft.conflicting_fields if isinstance(draft.conflicting_fields, list) else []
        conflict_items = [
            {
                "field_path": str(cf.get("field_path") or ""),
                "resolved": bool(cf.get("resolved", False)),
            }
            for cf in raw_conflicts[:10]
            if isinstance(cf, dict) and cf.get("field_path")
        ]
        raw_req_resources = draft.required_resources if isinstance(draft.required_resources, list) else []

        return {
            "mode": "single_draft",
            "draft": {
                "id": str(draft.id),
                "conversation_id": str(draft.conversation_id) if draft.conversation_id else None,
                "referring_hospital_code": (
                    draft.referring_hospital.code if draft.referring_hospital else None
                ),
                "referring_hospital_name": (
                    draft.referring_hospital.name if draft.referring_hospital else None
                ),
                "destination_hospital_id": (
                    str(draft.destination_hospital_id) if draft.destination_hospital_id else None
                ),
                "required_specialty_name": (
                    draft.required_specialty.name if draft.required_specialty else None
                ),
                "urgency_level": draft.urgency_level.value if draft.urgency_level else None,
                "extraction_status": draft.extraction_status.value,
                "is_validated": draft.is_validated,
                "missing_fields": [str(f) for f in (draft.missing_fields or [])[:15]],
                "conflicting_fields": conflict_items,
                "required_resources": [
                    redact_identifying_free_text(str(item), max_len=80)
                    for item in raw_req_resources[:15]
                ],
                "clinical_narrative_omitted": True,
                "updated_at": draft.updated_at.isoformat(),
                "created_at": draft.created_at.isoformat(),
            },
        }

    target_hospital = (
        _resolve_target_hospital(
            db, user=user, context=context, requested_hospital_id=args.hospital_id
        ).id
        if args.hospital_id is not None
        else None
    )
    try:
        listed = list_referral_drafts(
            db,
            user=user,
            hospital_id=target_hospital,
            extraction_status=args.extraction_status,
            urgency_level=args.urgency_level,
            is_validated=args.is_validated,
            limit=args.limit,
            offset=args.offset,
        )
    except ExtractionAccessDeniedError as exc:
        raise AIToolExecutionError(str(exc)) from exc

    return {
        "mode": "list",
        "total": listed.total,
        "limit": listed.limit,
        "offset": listed.offset,
        "has_more": listed.has_more,
        "items": [
            {
                "id": str(item.id),
                "conversation_id": str(item.conversation_id) if item.conversation_id else None,
                "referring_hospital_code": (
                    item.referring_hospital.code if item.referring_hospital else None
                ),
                "referring_hospital_name": (
                    item.referring_hospital.name if item.referring_hospital else None
                ),
                "required_specialty_name": item.required_specialty_name,
                "urgency_level": item.urgency_level.value if item.urgency_level else None,
                "extraction_status": item.extraction_status.value,
                "is_validated": item.is_validated,
                "clinical_narrative_omitted": True,
                "missing_fields_count": item.missing_fields_count,
                "conflicting_fields_count": item.conflicting_fields_count,
                "needs_verification_count": item.needs_verification_count,
                "updated_at": item.updated_at.isoformat(),
            }
            for item in listed.items
        ],
    }


# ---------------------------------------------------------------------------
# 5. Hospital Network Search Tool (Active Hospitals, Departments, Specialties)
# ---------------------------------------------------------------------------


class HospitalNetworkSearchToolInput(StrictToolInputModel):
    query: str | None = Field(default=None, max_length=100)
    city: str | None = Field(default=None, max_length=80)
    region: str | None = Field(default=None, max_length=80)
    specialty_query: str | None = Field(default=None, max_length=80)
    assigned_only: bool = Field(
        default=False,
        description="When true, return only hospitals in the caller's active assignments.",
    )
    limit: int = Field(default=10, ge=1, le=25)
    offset: int = Field(default=0, ge=0, le=200)


def _handle_search_hospital_network(
    raw_args: BaseModel,
    context: AIToolExecutionContext,
) -> dict[str, Any]:
    args = HospitalNetworkSearchToolInput.model_validate(raw_args)
    db, _, active_hospital_ids = _require_db_and_user(context)

    conditions: list[Any] = [Hospital.is_active.is_(True)]
    if args.assigned_only:
        conditions.append(Hospital.id.in_(active_hospital_ids))
    if args.query and args.query.strip():
        pattern = f"%{ _escape_ilike(args.query.strip()) }%"
        conditions.append(
            or_(
                Hospital.name.ilike(pattern, escape="\\"),
                Hospital.code.ilike(pattern, escape="\\"),
                Hospital.city.ilike(pattern, escape="\\"),
                Hospital.region.ilike(pattern, escape="\\"),
            )
        )
    if args.city and args.city.strip():
        conditions.append(
            Hospital.city.ilike(f"%{ _escape_ilike(args.city.strip()) }%", escape="\\")
        )
    if args.region and args.region.strip():
        conditions.append(
            Hospital.region.ilike(f"%{ _escape_ilike(args.region.strip()) }%", escape="\\")
        )
    if args.specialty_query and args.specialty_query.strip():
        spec_pattern = f"%{ _escape_ilike(args.specialty_query.strip()) }%"
        conditions.append(
            Hospital.departments.any(
                and_(
                    HospitalDepartment.is_active.is_(True),
                    or_(
                        HospitalDepartment.name.ilike(spec_pattern, escape="\\"),
                        HospitalDepartment.specialty.has(
                            and_(
                                Specialty.is_active.is_(True),
                                or_(
                                    Specialty.name.ilike(spec_pattern, escape="\\"),
                                    Specialty.code.ilike(spec_pattern, escape="\\"),
                                    Specialty.category.ilike(spec_pattern, escape="\\"),
                                ),
                            )
                        ),
                    ),
                )
            )
        )

    total = int(db.scalar(select(func.count(Hospital.id)).where(*conditions)) or 0)
    hospitals = list(
        db.scalars(
            select(Hospital)
            .options(
                selectinload(Hospital.departments).selectinload(HospitalDepartment.specialty)
            )
            .where(*conditions)
            .order_by(Hospital.name.asc())
            .offset(args.offset)
            .limit(args.limit)
        ).all()
    )

    spec_stmt = select(Specialty).where(Specialty.is_active.is_(True)).order_by(Specialty.name.asc())
    if args.specialty_query and args.specialty_query.strip():
        spec_pat = f"%{ _escape_ilike(args.specialty_query.strip()) }%"
        spec_stmt = spec_stmt.where(
            or_(
                Specialty.name.ilike(spec_pat, escape="\\"),
                Specialty.code.ilike(spec_pat, escape="\\"),
                Specialty.category.ilike(spec_pat, escape="\\"),
            )
        )
    elif args.query and args.query.strip():
        q_pat = f"%{ _escape_ilike(args.query.strip()) }%"
        spec_stmt = spec_stmt.where(
            or_(
                Specialty.name.ilike(q_pat, escape="\\"),
                Specialty.code.ilike(q_pat, escape="\\"),
            )
        )
    specialties = list(db.scalars(spec_stmt.limit(20)).all())

    hospital_items: list[dict[str, Any]] = []
    for hosp in hospitals:
        active_depts = sorted(
            (d for d in hosp.departments if d.is_active),
            key=lambda item: item.name.lower(),
        )
        hospital_items.append(
            {
                "id": str(hosp.id),
                "code": hosp.code,
                "name": hosp.name,
                "city": hosp.city,
                "region": hosp.region,
                "facility_level": hosp.facility_level,
                "is_assigned_to_user": hosp.id in active_hospital_ids,
                "departments": [
                    {
                        "id": str(dept.id),
                        "name": dept.name,
                        "code": dept.code,
                        "specialty_name": (
                            dept.specialty.name
                            if dept.specialty and dept.specialty.is_active
                            else None
                        ),
                        "specialty_code": (
                            dept.specialty.code
                            if dept.specialty and dept.specialty.is_active
                            else None
                        ),
                    }
                    for dept in active_depts[:20]
                ],
            }
        )

    return {
        "total": total,
        "limit": args.limit,
        "offset": args.offset,
        "has_more": (args.offset + len(hospital_items)) < total,
        "hospitals": hospital_items,
        "matching_specialties": [
            {
                "id": str(spec.id),
                "code": spec.code,
                "name": spec.name,
                "category": spec.category,
            }
            for spec in specialties
        ],
    }


# ---------------------------------------------------------------------------
# 6. Hospital Resources Tool (Verification Statuses & Timestamps Preserved)
# ---------------------------------------------------------------------------


class HospitalResourcesToolInput(StrictToolInputModel):
    hospital_id: uuid.UUID | None = None
    hospital_code: str | None = Field(default=None, max_length=32)
    resource_type: ResourceType | None = None
    specialty_query: str | None = Field(default=None, max_length=80)
    verified_only: bool = False
    limit: int = Field(default=20, ge=1, le=50)
    offset: int = Field(default=0, ge=0, le=500)


def _handle_get_hospital_resources(
    raw_args: BaseModel,
    context: AIToolExecutionContext,
) -> dict[str, Any]:
    args = HospitalResourcesToolInput.model_validate(raw_args)
    db, _, _ = _require_db_and_user(context)

    target_hospital: Hospital | None = None
    if args.hospital_id is not None:
        target_hospital = db.scalar(
            select(Hospital).where(
                Hospital.id == args.hospital_id,
                Hospital.is_active.is_(True),
            )
        )
        if target_hospital is None:
            raise AIToolExecutionError("Hospital was not found or is inactive.")
    elif args.hospital_code and args.hospital_code.strip():
        target_hospital = db.scalar(
            select(Hospital).where(
                func.upper(Hospital.code) == args.hospital_code.strip().upper(),
                Hospital.is_active.is_(True),
            )
        )
        if target_hospital is None:
            raise AIToolExecutionError("Hospital was not found or is inactive.")

    conditions: list[Any] = [
        Hospital.is_active.is_(True),
        HospitalResource.is_active.is_(True),
    ]
    if target_hospital is not None:
        conditions.append(HospitalResource.hospital_id == target_hospital.id)
    if args.resource_type is not None:
        conditions.append(HospitalResource.resource_type == args.resource_type)
    if args.specialty_query and args.specialty_query.strip():
        spec_pat = f"%{ _escape_ilike(args.specialty_query.strip()) }%"
        conditions.append(
            or_(
                HospitalResource.specialty.has(
                    and_(
                        Specialty.is_active.is_(True),
                        or_(
                            Specialty.name.ilike(spec_pat, escape="\\"),
                            Specialty.code.ilike(spec_pat, escape="\\"),
                        ),
                    )
                ),
                HospitalResource.department.has(
                    and_(
                        HospitalDepartment.is_active.is_(True),
                        HospitalDepartment.name.ilike(spec_pat, escape="\\"),
                    )
                ),
                HospitalResource.name.ilike(spec_pat, escape="\\"),
            )
        )
    if args.verified_only:
        conditions.extend(
            [
                HospitalResource.verification_status == VerificationStatus.VERIFIED,
                HospitalResource.is_demo_data.is_(False),
            ]
        )

    stmt = (
        select(HospitalResource)
        .join(Hospital, Hospital.id == HospitalResource.hospital_id)
        .options(
            selectinload(HospitalResource.hospital),
            selectinload(HospitalResource.department),
            selectinload(HospitalResource.specialty),
        )
        .where(*conditions)
        .order_by(Hospital.name.asc(), HospitalResource.resource_type.asc(), HospitalResource.name.asc())
    )
    rows = list(db.scalars(stmt).all())
    now = datetime.now(timezone.utc)

    serialized_items: list[dict[str, Any]] = []
    for row in rows:
        serialized = serialize_hospital_resource(row, now=now)
        eff_state = _effective_verification_state(
            raw_status=serialized.verification_status,
            is_verified=serialized.is_verified,
            is_stale=serialized.is_stale,
            is_demo_data=serialized.is_demo_data,
        )
        if args.verified_only and eff_state != "VERIFIED":
            continue
        is_verified_eff = eff_state == "VERIFIED"
        is_stale_eff = eff_state == "STALE"
        is_demo_eff = eff_state == "DEMO_ONLY"
        confirmed_live = (
            is_verified_eff
            and serialized.availability_status != ResourceAvailabilityStatus.UNKNOWN
        )
        serialized_items.append(
            {
                "id": str(serialized.id),
                "hospital_id": str(serialized.hospital_id),
                "hospital_code": row.hospital.code if row.hospital else None,
                "hospital_name": row.hospital.name if row.hospital else None,
                "department_name": serialized.department_name,
                "specialty_name": serialized.specialty_name,
                "resource_type": serialized.resource_type.value,
                "name": serialized.name,
                "code": serialized.code,
                "total_capacity": serialized.total_capacity,
                "available_capacity": serialized.available_capacity,
                "unit": serialized.unit,
                "availability_status": serialized.availability_status.value,
                "verification_status": eff_state,
                "recorded_verification_status": serialized.verification_status.value,
                "effective_verification_state": eff_state,
                "is_verified": is_verified_eff,
                "is_stale": is_stale_eff,
                "is_demo_data": is_demo_eff,
                "confirmed_current_availability": confirmed_live,
                "verified_at": serialized.verified_at.isoformat() if serialized.verified_at else None,
                "updated_at": serialized.updated_at.isoformat(),
                "created_at": serialized.created_at.isoformat(),
                "verification_advisory": _verification_advisory(
                    eff_state, serialized.availability_status
                ),
            }
        )

    total = len(serialized_items)
    page_items = serialized_items[args.offset : args.offset + args.limit]
    return {
        "hospital_filter": target_hospital.code if target_hospital else "ALL_ACTIVE_NETWORK",
        "total": total,
        "limit": args.limit,
        "offset": args.offset,
        "has_more": (args.offset + len(page_items)) < total,
        "items": page_items,
    }


# ---------------------------------------------------------------------------
# 7. Notifications Tool (Strict User + Active Hospital Ownership)
# ---------------------------------------------------------------------------


class NotificationsToolInput(StrictToolInputModel):
    unread_only: bool = False
    limit: int = Field(default=15, ge=1, le=50)
    offset: int = Field(default=0, ge=0, le=500)


def _handle_get_my_notifications(
    raw_args: BaseModel,
    context: AIToolExecutionContext,
) -> dict[str, Any]:
    args = NotificationsToolInput.model_validate(raw_args)
    db, user, active_hospital_ids = _require_db_and_user(context)

    # Strictly return notifications either targeted to the calling user (on active/null hospital)
    # OR hospital-wide queue notifications (recipient_user_id IS NULL) for their active hospitals.
    scope_filter = or_(
        and_(
            Notification.recipient_user_id == user.id,
            or_(
                Notification.hospital_id.is_(None),
                Notification.hospital_id.in_(active_hospital_ids),
            ),
        ),
        and_(
            Notification.recipient_user_id.is_(None),
            Notification.hospital_id.in_(active_hospital_ids),
        ),
    )

    conditions: list[Any] = [scope_filter]
    if args.unread_only:
        conditions.append(Notification.is_read.is_(False))

    total = int(db.scalar(select(func.count(Notification.id)).where(*conditions)) or 0)
    unread_count = int(
        db.scalar(
            select(func.count(Notification.id)).where(
                scope_filter,
                Notification.is_read.is_(False),
            )
        )
        or 0
    )
    rows = list(
        db.scalars(
            select(Notification)
            .options(selectinload(Notification.hospital))
            .where(*conditions)
            .order_by(Notification.created_at.desc())
            .offset(args.offset)
            .limit(args.limit)
        ).all()
    )

    return {
        "total": total,
        "unread_count": unread_count,
        "limit": args.limit,
        "offset": args.offset,
        "has_more": (args.offset + len(rows)) < total,
        "notification_text_omitted": True,
        "deidentification_notice": (
            "Notification free-text prose (title, message) is omitted from AI context "
            "to prevent free-text identifier exposure."
        ),
        "channels_configured": [ch.channel for ch in get_notification_channel_statuses() if ch.configured],
        "items": [
            {
                "id": str(row.id),
                "hospital_code": row.hospital.code if row.hospital else None,
                "referral_id": str(row.referral_id) if row.referral_id else None,
                "notification_type": row.notification_type,
                "notification_text_omitted": True,
                "is_read": row.is_read,
                "read_at": row.read_at.isoformat() if row.read_at else None,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ],
    }


DEFAULT_DB_TOOL_TIMEOUT_MS = 5000
MAX_DB_TOOL_TIMEOUT_MS = 30000


def _is_statement_timeout_error(exc: SQLAlchemyError) -> bool:
    """Return True when SQLAlchemy raised a PostgreSQL statement timeout / cancellation."""
    orig = getattr(exc, "orig", None)
    sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if sqlstate == "57014":
        return True
    detail = str(exc).lower()
    return "statement timeout" in detail or "canceling statement" in detail


@contextmanager
def scoped_db_statement_timeout(
    db: Session,
    *,
    timeout_ms: int = DEFAULT_DB_TOOL_TIMEOUT_MS,
) -> Iterator[None]:
    """Run read-only PostgreSQL AI tool queries under a savepoint-isolated SET LOCAL timeout.

    Uses a SAVEPOINT (begin_nested) and transaction-local `SET LOCAL statement_timeout`
    so timed-out queries roll back only the nested savepoint cleanly without poisoning the
    outer SQLAlchemy transaction or mutating connection-level defaults.
    """
    bounded_ms = max(1, min(int(timeout_ms), MAX_DB_TOOL_TIMEOUT_MS))
    bind = db.get_bind()
    dialect_name = bind.dialect.name if bind is not None else ""
    if dialect_name != "postgresql":
        yield
        return

    nested = db.begin_nested()
    rolled_back = False
    try:
        db.execute(text(f"SET LOCAL statement_timeout = {bounded_ms}"))
        yield
        if nested.is_active:
            nested.commit()
    except SQLAlchemyError as exc:
        if nested.is_active:
            nested.rollback()
            rolled_back = True
        if _is_statement_timeout_error(exc):
            raise AIToolExecutionError(
                "Database query exceeded its statement timeout limit. Narrow filters and try again."
            ) from exc
        raise
    except Exception:
        if nested.is_active:
            nested.rollback()
            rolled_back = True
        raise
    finally:
        if not rolled_back and db.is_active and db.in_transaction():
            db.execute(text("SET LOCAL statement_timeout = DEFAULT"))


def _with_db_statement_timeout(
    handler: Callable[[BaseModel, AIToolExecutionContext], dict[str, Any]],
) -> Callable[[BaseModel, AIToolExecutionContext], dict[str, Any]]:
    """Wrap an AI DB tool handler with transaction-local statement timeout protection."""

    def _wrapped(raw_args: BaseModel, context: AIToolExecutionContext) -> dict[str, Any]:
        if context.db is None:
            return handler(raw_args, context)
        configured_ms = (
            context.db_statement_timeout_ms
            if context.db_statement_timeout_ms is not None and context.db_statement_timeout_ms > 0
            else DEFAULT_DB_TOOL_TIMEOUT_MS
        )
        with scoped_db_statement_timeout(context.db, timeout_ms=configured_ms):
            return handler(raw_args, context)

    return _wrapped


def build_database_tool_registry() -> AIToolRegistry:
    """Create the Checkpoint 2 allowlist registry of strictly read-only database tools."""
    return AIToolRegistry(
        [
            ApprovedAITool(
                name="get_dashboard_summary",
                description=(
                    "Retrieve authorized hospital-specific operational referral counts, statuses, "
                    "pending actions, and recent activity across referring and receiving scopes."
                ),
                input_schema=DashboardSummaryToolInput,
                handler=_with_db_statement_timeout(_handle_get_dashboard_summary),
                read_only=True,
            ),
            ApprovedAITool(
                name="search_referrals",
                description=(
                    "Search outgoing (referring) or incoming (receiving) referrals within the "
                    "liaison's authorized active hospitals by code, keyword, status, urgency, or date."
                ),
                input_schema=ReferralSearchToolInput,
                handler=_with_db_statement_timeout(_handle_search_referrals),
                read_only=True,
            ),
            ApprovedAITool(
                name="get_referral_details",
                description=(
                    "Retrieve detailed information for a specific authorized referral by referral_id "
                    "or referral_code, including hospitals, status, timeline, responses, and appointments."
                ),
                input_schema=ReferralDetailsToolInput,
                handler=_with_db_statement_timeout(_handle_get_referral_details),
                read_only=True,
            ),
            ApprovedAITool(
                name="get_my_referral_drafts",
                description=(
                    "Retrieve referral drafts owned by the authenticated liaison at their active "
                    "hospitals, including extraction status and missing/conflicting fields."
                ),
                input_schema=ReferralDraftsToolInput,
                handler=_with_db_statement_timeout(_handle_get_my_referral_drafts),
                read_only=True,
            ),
            ApprovedAITool(
                name="search_hospital_network",
                description=(
                    "Search active hospitals in the Referrix network along with their active "
                    "departments and specialties."
                ),
                input_schema=HospitalNetworkSearchToolInput,
                handler=_with_db_statement_timeout(_handle_search_hospital_network),
                read_only=True,
            ),
            ApprovedAITool(
                name="get_hospital_resources",
                description=(
                    "Retrieve hospital beds, ICU/NICU beds, equipment, diagnostics, and clinical "
                    "resources with explicit verification statuses (VERIFIED, UNVERIFIED, DEMO_ONLY, STALE) "
                    "and timestamps."
                ),
                input_schema=HospitalResourcesToolInput,
                handler=_with_db_statement_timeout(_handle_get_hospital_resources),
                read_only=True,
            ),
            ApprovedAITool(
                name="get_my_notifications",
                description=(
                    "Retrieve notifications belonging to the authenticated liaison and their "
                    "authorized active hospital queues."
                ),
                input_schema=NotificationsToolInput,
                handler=_with_db_statement_timeout(_handle_get_my_notifications),
                read_only=True,
            ),
        ]
    )
