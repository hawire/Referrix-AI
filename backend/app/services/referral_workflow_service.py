"""Transactional services for Phases 10-11 referral submission, review, and alternative routing."""

from datetime import datetime, timezone
from decimal import Decimal
import secrets
from typing import Literal
import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings, get_settings
from app.models.conversation import ReferralDraft
from app.models.coordination import Appointment, Transfer
from app.models.enums import (
    DestinationAttemptStatus,
    DraftExtractionStatus,
    LiaisonRole,
    ReferralDecision,
    ReferralStatus,
    UrgencyLevel,
    UserRole,
)
from app.models.governance import AuditLog
from app.models.hospital import Hospital, HospitalResource
from app.models.referral import (
    Referral,
    ReferralDestinationAttempt,
    ReferralDocument,
    ReferralResponse,
)
from app.models.user import User
from app.schemas.auth import HospitalSummary, LiaisonAssignmentResponse
from app.schemas.coordination import AppointmentResponse, TransferResponse
from app.schemas.extraction import StructuredReferralData
from app.schemas.matching import HospitalMatchRequest
from app.schemas.referral_workflow import (
    AlternativeMatchResponse,
    DestinationAttemptResponse,
    ReceivingDecisionRequest,
    ReferralCancelRequest,
    ReferralDecisionResponseItem,
    ReferralDetailResponse,
    ReferralListResponse,
    ReferralRerouteRequest,
    ReferralSubmitRequest,
    ReferralSummaryResponse,
    ReferralTimelineEventResponse,
    ReferringProvideInfoRequest,
)
from app.services.audit_service import record_audit_log
from app.services.document_service import _serialize_document
from app.services.hospital_resource_service import serialize_hospital_resource
from app.services.hospital_scope_service import (
    LIAISON_USER_ROLES,
    LiaisonScopeForbiddenError,
    expected_liaison_role_for_user,
    list_active_liaison_hospital_ids,
    list_active_role_assignments,
    resolve_authorized_hospital_scope,
)
from app.services.matching_service import match_hospitals_for_referral
from app.services.notification_service import create_workflow_notification


class ReferralNotFoundError(Exception):
    """Raised when a referral or source draft does not exist."""


class ReferralAccessDeniedError(Exception):
    """Raised when caller violates role or hospital-scoped isolation rules."""


class ReferralValidationError(Exception):
    """Raised when referral input or confirmation rules fail."""


class ReferralConflictError(Exception):
    """Raised on duplicate submission or invalid workflow state transitions."""


ALLOWED_REFERRAL_TRANSITIONS: dict[ReferralStatus, frozenset[ReferralStatus]] = {
    ReferralStatus.REFERRAL_DRAFT: frozenset({ReferralStatus.REFERRAL_SUBMITTED, ReferralStatus.CANCELLED}),
    ReferralStatus.REFERRAL_SUBMITTED: frozenset(
        {
            ReferralStatus.RECEIVING_HOSPITAL_REVIEW,
            ReferralStatus.ACCEPTED,
            ReferralStatus.REJECTED,
            ReferralStatus.ADDITIONAL_INFO_REQUESTED,
            ReferralStatus.ALTERNATIVE_COORDINATION,
            ReferralStatus.CANCELLED,
        }
    ),
    ReferralStatus.RECEIVING_HOSPITAL_REVIEW: frozenset(
        {
            ReferralStatus.ACCEPTED,
            ReferralStatus.REJECTED,
            ReferralStatus.ADDITIONAL_INFO_REQUESTED,
            ReferralStatus.ALTERNATIVE_COORDINATION,
            ReferralStatus.CANCELLED,
        }
    ),
    ReferralStatus.ADDITIONAL_INFO_REQUESTED: frozenset(
        {
            ReferralStatus.RECEIVING_HOSPITAL_REVIEW,
            ReferralStatus.ACCEPTED,
            ReferralStatus.REJECTED,
            ReferralStatus.ALTERNATIVE_COORDINATION,
            ReferralStatus.CANCELLED,
        }
    ),
    ReferralStatus.REJECTED: frozenset(
        {
            ReferralStatus.ALTERNATIVE_COORDINATION,
            ReferralStatus.REFERRAL_SUBMITTED,
            ReferralStatus.CANCELLED,
        }
    ),
    ReferralStatus.ALTERNATIVE_COORDINATION: frozenset(
        {
            ReferralStatus.REFERRAL_SUBMITTED,
            ReferralStatus.CANCELLED,
        }
    ),
    ReferralStatus.ACCEPTED: frozenset(
        {
            ReferralStatus.APPOINTMENT_CONFIRMED,
            ReferralStatus.TRANSFER_COORDINATED,
            ReferralStatus.HANDOVER,
            ReferralStatus.COMPLETED,
            ReferralStatus.CANCELLED,
        }
    ),
    ReferralStatus.APPOINTMENT_CONFIRMED: frozenset(
        {
            ReferralStatus.TRANSFER_COORDINATED,
            ReferralStatus.HANDOVER,
            ReferralStatus.COMPLETED,
            ReferralStatus.CANCELLED,
        }
    ),
    ReferralStatus.TRANSFER_COORDINATED: frozenset(
        {
            ReferralStatus.HANDOVER,
            ReferralStatus.COMPLETED,
            ReferralStatus.CANCELLED,
        }
    ),
    ReferralStatus.HANDOVER: frozenset({ReferralStatus.COMPLETED}),
    ReferralStatus.COMPLETED: frozenset(),
    ReferralStatus.CANCELLED: frozenset(),
}


def validate_referral_transition(current: ReferralStatus, target: ReferralStatus) -> None:
    """Enforce allowed 16-stage referral state transitions strictly."""
    if target not in ALLOWED_REFERRAL_TRANSITIONS.get(current, frozenset()):
        raise ReferralConflictError(
            f"Invalid referral status transition from '{current.value}' to '{target.value}'."
        )


def _generate_referral_code(session: Session) -> str:
    date_part = datetime.now(timezone.utc).strftime("%Y%m%d")
    for _ in range(10):
        suffix = secrets.token_hex(3).upper()
        candidate = f"REF-{date_part}-{suffix}"
        exists = session.scalar(select(Referral.id).where(Referral.referral_code == candidate))
        if exists is None:
            return candidate
    return f"REF-{date_part}-{uuid.uuid4().hex[:8].upper()}"


def serialize_appointment(app_obj: Appointment) -> AppointmentResponse:
    """Serialize an Appointment ORM model cleanly."""
    return AppointmentResponse(
        id=app_obj.id,
        referral_id=app_obj.referral_id,
        hospital_id=app_obj.hospital_id,
        hospital_name=app_obj.hospital.name,
        hospital_code=app_obj.hospital.code,
        department_id=app_obj.department_id,
        department_name=app_obj.department.name if app_obj.department else None,
        confirmed_by_user_id=app_obj.confirmed_by_user_id,
        confirmed_by_name=app_obj.confirmed_by_user.full_name if app_obj.confirmed_by_user else None,
        scheduled_start=app_obj.scheduled_start,
        scheduled_end=app_obj.scheduled_end,
        location_details=app_obj.location_details,
        attending_clinician=app_obj.attending_clinician,
        status=app_obj.status,
        notes=app_obj.notes,
        created_at=app_obj.created_at,
        updated_at=app_obj.updated_at,
    )


def serialize_transfer(tr: Transfer) -> TransferResponse:
    """Serialize a Transfer ORM model cleanly."""
    return TransferResponse(
        id=tr.id,
        referral_id=tr.referral_id,
        from_hospital_id=tr.from_hospital_id,
        from_hospital_code=tr.from_hospital.code,
        from_hospital_name=tr.from_hospital.name,
        to_hospital_id=tr.to_hospital_id,
        to_hospital_code=tr.to_hospital.code,
        to_hospital_name=tr.to_hospital.name,
        coordinated_by_user_id=tr.coordinated_by_user_id,
        coordinated_by_name=tr.coordinated_by_user.full_name if tr.coordinated_by_user else None,
        handover_received_by_user_id=tr.handover_received_by_user_id,
        handover_received_by_name=(
            tr.handover_received_by_user.full_name if tr.handover_received_by_user else None
        ),
        transport_mode=tr.transport_mode,
        escort_details=tr.escort_details,
        status=tr.status,
        departed_at=tr.departed_at,
        arrived_at=tr.arrived_at,
        handover_completed_at=tr.handover_completed_at,
        handover_notes=tr.handover_notes,
        created_at=tr.created_at,
        updated_at=tr.updated_at,
    )


def assert_not_referral_creator_for_receiving_action(
    referral: Referral,
    user: User,
    action_description: str,
) -> None:
    """Prevent a referral's creator from performing receiving-side actions on it."""
    if referral.created_by_user_id == user.id:
        raise ReferralAccessDeniedError(
            f"Self-review restriction: you cannot {action_description} a referral you "
            "personally created. Another authorized liaison at the receiving hospital "
            "must perform this action."
        )


def _compute_allowed_actions(
    user: User,
    referral: Referral,
    allowed_hospital_ids: set[uuid.UUID] | None = None,
) -> list[str]:
    if user.role not in LIAISON_USER_ROLES:
        return []

    hospital_ids = allowed_hospital_ids if allowed_hospital_ids is not None else set()
    actions: list[str] = []

    is_referring_side = referral.referring_hospital_id in hospital_ids
    is_receiving_side = (
        referral.status != ReferralStatus.REFERRAL_DRAFT
        and referral.current_receiving_hospital_id in hospital_ids
    )
    is_creator = referral.created_by_user_id == user.id

    if is_referring_side:
        if referral.status == ReferralStatus.ADDITIONAL_INFO_REQUESTED:
            actions.append("provide_info")
        if referral.status in {
            ReferralStatus.REJECTED,
            ReferralStatus.ALTERNATIVE_COORDINATION,
            ReferralStatus.ADDITIONAL_INFO_REQUESTED,
            ReferralStatus.REFERRAL_SUBMITTED,
        }:
            actions.append("reroute")
        if referral.status in {
            ReferralStatus.ACCEPTED,
            ReferralStatus.APPOINTMENT_CONFIRMED,
        }:
            actions.append("coordinate_transfer")
        if referral.status in {
            ReferralStatus.ACCEPTED,
            ReferralStatus.APPOINTMENT_CONFIRMED,
            ReferralStatus.TRANSFER_COORDINATED,
        }:
            actions.append("update_transfer")
        if referral.status not in {ReferralStatus.COMPLETED, ReferralStatus.CANCELLED}:
            actions.append("cancel")

    if is_receiving_side and not is_creator:
        if referral.status == ReferralStatus.REFERRAL_SUBMITTED:
            actions.append("mark_under_review")
        if referral.status in {
            ReferralStatus.REFERRAL_SUBMITTED,
            ReferralStatus.RECEIVING_HOSPITAL_REVIEW,
            ReferralStatus.ADDITIONAL_INFO_REQUESTED,
        }:
            actions.extend(["accept", "reject", "request_info"])
        if referral.status in {
            ReferralStatus.ACCEPTED,
            ReferralStatus.APPOINTMENT_CONFIRMED,
            ReferralStatus.TRANSFER_COORDINATED,
            ReferralStatus.HANDOVER,
        }:
            actions.extend(["manage_appointments", "update_transfer"])

    return list(dict.fromkeys(actions))


def _load_scoped_referral(
    session: Session,
    *,
    user: User,
    referral_id: uuid.UUID,
    required_side: Literal["referring", "receiving", "any"] = "any",
    for_update: bool = False,
) -> tuple[Referral, set[uuid.UUID]]:
    stmt = (
        select(Referral)
        .options(
            selectinload(Referral.referring_hospital),
            selectinload(Referral.current_receiving_hospital),
            selectinload(Referral.created_by_user),
            selectinload(Referral.required_specialty),
            selectinload(Referral.draft),
            selectinload(Referral.documents).selectinload(ReferralDocument.generated_by_user),
            selectinload(Referral.destination_attempts).selectinload(
                ReferralDestinationAttempt.receiving_hospital
            ),
            selectinload(Referral.responses).selectinload(ReferralResponse.hospital),
            selectinload(Referral.responses).selectinload(ReferralResponse.responder_user),
            selectinload(Referral.appointments).selectinload(Appointment.hospital),
            selectinload(Referral.appointments).selectinload(Appointment.department),
            selectinload(Referral.appointments).selectinload(Appointment.confirmed_by_user),
            selectinload(Referral.transfers).selectinload(Transfer.from_hospital),
            selectinload(Referral.transfers).selectinload(Transfer.to_hospital),
            selectinload(Referral.transfers).selectinload(Transfer.coordinated_by_user),
            selectinload(Referral.transfers).selectinload(Transfer.handover_received_by_user),
        )
        .where(Referral.id == referral_id)
        .execution_options(populate_existing=True)
    )
    if for_update:
        stmt = stmt.with_for_update()

    referral = session.scalar(stmt)
    if referral is None:
        raise ReferralNotFoundError("Referral not found.")

    if user.role not in LIAISON_USER_ROLES:
        raise ReferralAccessDeniedError("Only authorized hospital liaisons may access referrals.")

    allowed_ids = list_active_liaison_hospital_ids(session, user=user)
    if not allowed_ids:
        raise ReferralAccessDeniedError(
            "Access denied: no active hospital assignment is configured for your account."
        )

    is_referring_side = referral.referring_hospital_id in allowed_ids
    is_receiving_side = (
        referral.status != ReferralStatus.REFERRAL_DRAFT
        and referral.current_receiving_hospital_id in allowed_ids
    )

    if required_side == "referring":
        if not is_referring_side:
            raise ReferralAccessDeniedError(
                "Access denied: referral belongs to a hospital outside your referring assignments."
            )
        return referral, allowed_ids

    if required_side == "receiving":
        if not is_receiving_side:
            raise ReferralAccessDeniedError(
                "Access denied: referral is not currently routed to your assigned receiving hospital."
            )
        return referral, allowed_ids

    if not (is_referring_side or is_receiving_side):
        raise ReferralAccessDeniedError(
            "Access denied: referral is outside your active hospital assignments."
        )
    return referral, allowed_ids


def _serialize_referral_summary(ref: Referral) -> ReferralSummaryResponse:
    return ReferralSummaryResponse(
        id=ref.id,
        referral_code=ref.referral_code,
        draft_id=ref.draft_id,
        referring_hospital=HospitalSummary.model_validate(ref.referring_hospital),
        current_receiving_hospital=(
            HospitalSummary.model_validate(ref.current_receiving_hospital)
            if ref.current_receiving_hospital
            else None
        ),
        required_specialty_id=ref.required_specialty_id,
        required_specialty_name=ref.required_specialty.name if ref.required_specialty else None,
        status=ref.status,
        urgency_level=ref.urgency_level,
        patient_synthetic_ref=ref.patient_synthetic_ref,
        clinical_summary=ref.clinical_summary,
        submitted_at=ref.submitted_at,
        completed_at=ref.completed_at,
        created_by_user_id=ref.created_by_user_id,
        created_by_name=ref.created_by_user.full_name if ref.created_by_user else None,
        attempts_count=len(ref.destination_attempts),
        documents_count=len(ref.documents),
        updated_at=ref.updated_at,
        created_at=ref.created_at,
    )


def _serialize_referral_detail(
    session: Session,
    *,
    user: User,
    ref: Referral,
    allowed_hospital_ids: set[uuid.UUID] | None = None,
) -> ReferralDetailResponse:
    audit_logs = list(
        session.scalars(
            select(AuditLog)
            .options(selectinload(AuditLog.actor_user), selectinload(AuditLog.hospital))
            .where(
                or_(
                    (AuditLog.resource_type == "referral") & (AuditLog.resource_id == str(ref.id)),
                    (AuditLog.resource_type == "appointment")
                    & (AuditLog.resource_id.in_([str(a.id) for a in ref.appointments] or ["none"])),
                    (AuditLog.resource_type == "transfer")
                    & (AuditLog.resource_id.in_([str(t.id) for t in ref.transfers] or ["none"])),
                )
            )
            .order_by(AuditLog.created_at.desc())
        ).all()
    )

    structured = (
        StructuredReferralData.model_validate(ref.draft.extracted_data)
        if ref.draft is not None and ref.draft.extracted_data
        else None
    )

    return ReferralDetailResponse(
        id=ref.id,
        referral_code=ref.referral_code,
        draft_id=ref.draft_id,
        conversation_id=ref.conversation_id,
        referring_hospital=HospitalSummary.model_validate(ref.referring_hospital),
        current_receiving_hospital=(
            HospitalSummary.model_validate(ref.current_receiving_hospital)
            if ref.current_receiving_hospital
            else None
        ),
        required_specialty_id=ref.required_specialty_id,
        required_specialty_name=ref.required_specialty.name if ref.required_specialty else None,
        status=ref.status,
        urgency_level=ref.urgency_level,
        patient_synthetic_ref=ref.patient_synthetic_ref,
        clinical_summary=ref.clinical_summary,
        submitted_at=ref.submitted_at,
        completed_at=ref.completed_at,
        created_by_user_id=ref.created_by_user_id,
        created_by_name=ref.created_by_user.full_name if ref.created_by_user else None,
        structured_data=structured,
        documents=[
            _serialize_document(doc, ref.draft, ref)
            for doc in sorted(ref.documents, key=lambda d: d.version, reverse=True)
        ],
        destination_attempts=[
            DestinationAttemptResponse(
                id=att.id,
                referral_id=att.referral_id,
                receiving_hospital_id=att.receiving_hospital_id,
                receiving_hospital_name=att.receiving_hospital.name,
                receiving_hospital_code=att.receiving_hospital.code,
                attempt_number=att.attempt_number,
                status=att.status,
                match_score=float(att.match_score) if att.match_score is not None else None,
                match_rationale=att.match_rationale,
                change_reason=att.change_reason,
                is_active_attempt=att.is_active_attempt,
                submitted_at=att.submitted_at,
                decided_at=att.decided_at,
                created_at=att.created_at,
            )
            for att in sorted(ref.destination_attempts, key=lambda a: a.attempt_number)
        ],
        responses=[
            ReferralDecisionResponseItem(
                id=resp.id,
                referral_id=resp.referral_id,
                destination_attempt_id=resp.destination_attempt_id,
                hospital_id=resp.hospital_id,
                hospital_code=resp.hospital.code,
                hospital_name=resp.hospital.name,
                responder_user_id=resp.responder_user_id,
                responder_name=resp.responder_user.full_name,
                decision=resp.decision,
                reason=resp.reason,
                requested_information=resp.requested_information,
                verified_resources_snapshot=resp.verified_resources_snapshot,
                responded_at=resp.responded_at,
            )
            for resp in sorted(ref.responses, key=lambda r: r.responded_at, reverse=True)
        ],
        appointments=[
            serialize_appointment(app_obj)
            for app_obj in sorted(ref.appointments, key=lambda a: a.scheduled_start)
        ],
        transfers=[
            serialize_transfer(tr)
            for tr in sorted(ref.transfers, key=lambda t: t.created_at, reverse=True)
        ],
        timeline=[
            ReferralTimelineEventResponse(
                id=log.id,
                action=log.action,
                outcome=log.outcome,
                actor_name=log.actor_user.full_name if log.actor_user else None,
                hospital_code=log.hospital.code if log.hospital else None,
                details=log.details,
                created_at=log.created_at,
            )
            for log in audit_logs
        ],
        allowed_next_actions=_compute_allowed_actions(
            user,
            ref,
            allowed_hospital_ids
            if allowed_hospital_ids is not None
            else list_active_liaison_hospital_ids(session, user=user),
        ),
        created_at=ref.created_at,
        updated_at=ref.updated_at,
    )


def submit_referral_from_draft(
    session: Session,
    *,
    user: User,
    payload: ReferralSubmitRequest,
    settings: Settings | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> ReferralDetailResponse:
    """Transactionally submit a confirmed referral draft, preventing duplicates and linking documents."""
    cfg = settings or get_settings()
    if user.role not in LIAISON_USER_ROLES:
        raise ReferralAccessDeniedError("Only authorized hospital liaisons may submit referrals.")
    if not payload.confirm_information:
        raise ReferralValidationError(
            "Explicit liaison confirmation (confirm_information=true) is required before submitting."
        )

    allowed_ids = list_active_liaison_hospital_ids(session, user=user)
    if not allowed_ids:
        raise ReferralAccessDeniedError("No active hospital assignment is configured.")

    # Row-level lock guarantees duplicate requests cannot double-submit the same draft.
    draft = session.scalar(
        select(ReferralDraft)
        .options(
            selectinload(ReferralDraft.referring_hospital),
            selectinload(ReferralDraft.required_specialty),
            selectinload(ReferralDraft.documents),
        )
        .where(ReferralDraft.id == payload.draft_id)
        .with_for_update()
    )
    if draft is None:
        raise ReferralNotFoundError("Referral draft not found.")
    if draft.created_by_user_id != user.id or draft.referring_hospital_id not in allowed_ids:
        raise ReferralAccessDeniedError("Access denied: you do not own this referral draft.")

    existing_referral = session.scalar(select(Referral).where(Referral.draft_id == draft.id))
    if existing_referral is not None:
        raise ReferralConflictError(
            f"Duplicate submission prevented: draft has already been submitted as {existing_referral.referral_code}."
        )

    if draft.extraction_status == DraftExtractionStatus.HAS_CONFLICTS:
        raise ReferralValidationError(
            "Resolve conflicting extracted fields before submitting this referral."
        )

    if not draft.clinical_summary and not draft.chief_complaint:
        raise ReferralValidationError(
            "Cannot submit an empty referral draft: complete clinical summary or chief complaint first."
        )

    if draft.conversation_id is None:
        structured = StructuredReferralData.model_validate(draft.extracted_data or {})
        has_patient_identity = bool(
            structured.patient_identification.patient_full_name.value
            or structured.patient_identification.patient_id.value
            or draft.patient_synthetic_ref
        )
        missing_required: list[str] = []
        if not has_patient_identity:
            missing_required.append("Patient full name or patient identifier")
        if not draft.chief_complaint:
            missing_required.append("Presenting complaint")
        if not structured.referral_details.referral_reason.value:
            missing_required.append("Referral reason")
        if not (draft.required_specialty_id or structured.referral_details.requested_specialty.value):
            missing_required.append("Required medical specialty")
        if draft.urgency_level is None:
            missing_required.append("Urgency level")
        if missing_required:
            raise ReferralValidationError(
                "Please complete required referral fields before submitting: "
                + ", ".join(missing_required)
                + "."
            )

    if payload.destination_hospital_id == draft.referring_hospital_id:
        raise ReferralValidationError("Receiving hospital cannot be the same as the referring hospital.")

    dest_hospital = session.get(Hospital, payload.destination_hospital_id)
    if dest_hospital is None or not dest_hospital.is_active:
        raise ReferralValidationError("Selected receiving hospital does not exist or is inactive.")

    now = datetime.now(timezone.utc)
    short_tag = str(draft.id).split("-")[0].upper()
    synthetic_ref = (
        draft.patient_synthetic_ref
        or f"PAT-{short_tag} ({draft.patient_age_group_or_age or 'Age Unspecified'}, {draft.patient_sex or 'Sex Unspecified'})"
    )[:120]
    summary_text = (
        draft.clinical_summary
        or f"Chief complaint: {draft.chief_complaint or 'Unspecified'}."
    )
    if payload.submission_notes and payload.submission_notes.strip():
        summary_text = f"{summary_text}\nLiaison submission note: {payload.submission_notes.strip()}"

    ref_code = _generate_referral_code(session)
    referral = Referral(
        referral_code=ref_code,
        draft_id=draft.id,
        conversation_id=draft.conversation_id,
        referring_hospital_id=draft.referring_hospital_id,
        current_receiving_hospital_id=dest_hospital.id,
        created_by_user_id=user.id,
        required_specialty_id=draft.required_specialty_id,
        status=ReferralStatus.REFERRAL_SUBMITTED,
        urgency_level=draft.urgency_level or UrgencyLevel.URGENT,
        patient_synthetic_ref=synthetic_ref,
        clinical_summary=summary_text,
        submitted_at=now,
        is_demo_data=False,
    )
    session.add(referral)
    session.flush()

    draft.destination_hospital_id = dest_hospital.id
    draft.liaison_confirmed = True
    draft.confirmed_at = now
    draft.patient_synthetic_ref = synthetic_ref

    for doc in draft.documents:
        doc.referral_id = referral.id

    attempt = ReferralDestinationAttempt(
        referral_id=referral.id,
        receiving_hospital_id=dest_hospital.id,
        attempt_number=1,
        status=DestinationAttemptStatus.SUBMITTED,
        initiated_by_user_id=user.id,
        match_score=Decimal(str(round(payload.match_score, 2))) if payload.match_score is not None else None,
        match_rationale=payload.match_rationale,
        is_active_attempt=True,
        submitted_at=now,
    )
    session.add(attempt)

    spec_label = draft.required_specialty.name if draft.required_specialty else "Unspecified specialty"
    create_workflow_notification(
        session,
        notification_type="REFERRAL_SUBMITTED",
        title=f"New incoming referral {ref_code}",
        message=(
            f"Incoming {referral.urgency_level.value} referral {ref_code} from "
            f"{draft.referring_hospital.code} requesting {spec_label} review."
        ),
        hospital_id=dest_hospital.id,
        referral_id=referral.id,
        settings=cfg,
    )

    record_audit_log(
        session,
        actor_user_id=user.id,
        hospital_id=draft.referring_hospital_id,
        action="REFERRAL_SUBMITTED",
        resource_type="referral",
        resource_id=str(referral.id),
        details={
            "referral_code": ref_code,
            "destination_hospital_id": str(dest_hospital.id),
            "destination_hospital_code": dest_hospital.code,
            "urgency_level": referral.urgency_level.value,
            "documents_linked": len(draft.documents),
        },
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()

    loaded, _ = _load_scoped_referral(session, user=user, referral_id=referral.id)
    return _serialize_referral_detail(session, user=user, ref=loaded)


def list_scoped_referrals(
    session: Session,
    *,
    user: User,
    hospital_id: uuid.UUID | None = None,
    scope: LiaisonRole | None = None,
    status_filter: ReferralStatus | None = None,
    urgency_level: UrgencyLevel | None = None,
    search: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> ReferralListResponse:
    """Return paginated hospital-isolated outgoing (referring) or incoming (receiving) referrals."""
    try:
        role_scope = scope or expected_liaison_role_for_user(user)
        selected_hospital, active_assignments = resolve_authorized_hospital_scope(
            session,
            user=user,
            required_role=role_scope,
            requested_hospital_id=hospital_id,
        )
    except LiaisonScopeForbiddenError as exc:
        raise ReferralAccessDeniedError(str(exc)) from exc

    if role_scope == LiaisonRole.REFERRING:
        conditions = [Referral.referring_hospital_id == selected_hospital.id]
    else:
        conditions = [
            Referral.current_receiving_hospital_id == selected_hospital.id,
            Referral.status != ReferralStatus.REFERRAL_DRAFT,
        ]

    if status_filter is not None:
        conditions.append(Referral.status == status_filter)
    if urgency_level is not None:
        conditions.append(Referral.urgency_level == urgency_level)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        conditions.append(
            Referral.referral_code.ilike(pattern) | Referral.clinical_summary.ilike(pattern)
        )

    total = int(session.scalar(select(func.count(Referral.id)).where(*conditions)) or 0)
    rows = list(
        session.scalars(
            select(Referral)
            .options(
                selectinload(Referral.referring_hospital),
                selectinload(Referral.current_receiving_hospital),
                selectinload(Referral.required_specialty),
                selectinload(Referral.created_by_user),
                selectinload(Referral.destination_attempts),
                selectinload(Referral.documents),
            )
            .where(*conditions)
            .order_by(Referral.updated_at.desc(), Referral.created_at.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )

    return ReferralListResponse(
        items=[_serialize_referral_summary(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + len(rows)) < total,
        selected_hospital=HospitalSummary.model_validate(selected_hospital),
        active_assignments=[LiaisonAssignmentResponse.model_validate(a) for a in active_assignments],
        role_scope=role_scope,
    )


def get_referral_detail(
    session: Session,
    *,
    user: User,
    referral_id: uuid.UUID,
) -> ReferralDetailResponse:
    """Return full authorized referral details within caller hospital scope."""
    ref, allowed_ids = _load_scoped_referral(
        session,
        user=user,
        referral_id=referral_id,
        required_side="any",
    )
    return _serialize_referral_detail(session, user=user, ref=ref, allowed_hospital_ids=allowed_ids)


def mark_referral_under_review(
    session: Session,
    *,
    user: User,
    referral_id: uuid.UUID,
    settings: Settings | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> ReferralDetailResponse:
    """Acknowledge receipt of a submitted referral by a receiving-hospital liaison."""
    ref, _ = _load_scoped_referral(
        session,
        user=user,
        referral_id=referral_id,
        required_side="receiving",
        for_update=True,
    )
    assert_not_referral_creator_for_receiving_action(ref, user, "mark as under review")
    validate_referral_transition(ref.status, ReferralStatus.RECEIVING_HOSPITAL_REVIEW)

    ref.status = ReferralStatus.RECEIVING_HOSPITAL_REVIEW
    for att in ref.destination_attempts:
        if att.is_active_attempt:
            att.status = DestinationAttemptStatus.UNDER_REVIEW

    receiving_code = ref.current_receiving_hospital.code if ref.current_receiving_hospital else "Receiving Hospital"
    create_workflow_notification(
        session,
        notification_type="REFERRAL_RECEIVED",
        title=f"Referral {ref.referral_code} under review",
        message=f"{receiving_code} marked referral {ref.referral_code} as under clinical review.",
        hospital_id=ref.referring_hospital_id,
        referral_id=ref.id,
        settings=settings,
    )
    record_audit_log(
        session,
        actor_user_id=user.id,
        hospital_id=ref.current_receiving_hospital_id,
        action="REFERRAL_UNDER_REVIEW",
        resource_type="referral",
        resource_id=str(ref.id),
        details={"referral_code": ref.referral_code},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    loaded, allowed_ids = _load_scoped_referral(session, user=user, referral_id=ref.id)
    return _serialize_referral_detail(session, user=user, ref=loaded, allowed_hospital_ids=allowed_ids)


def record_receiving_decision(
    session: Session,
    *,
    user: User,
    referral_id: uuid.UUID,
    payload: ReceivingDecisionRequest,
    settings: Settings | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> ReferralDetailResponse:
    """Record receiving liaison decision (Accept, Reject with reason, or Request Info)."""
    if payload.decision not in {
        ReferralDecision.ACCEPTED,
        ReferralDecision.REJECTED,
        ReferralDecision.ADDITIONAL_INFO_REQUESTED,
    }:
        raise ReferralValidationError("Decision must be ACCEPTED, REJECTED, or ADDITIONAL_INFO_REQUESTED.")

    clean_reason = (payload.reason or "").strip() or None
    if payload.decision == ReferralDecision.REJECTED and not clean_reason:
        raise ReferralValidationError("A clear rejection reason is required when rejecting a referral.")
    if payload.decision == ReferralDecision.ADDITIONAL_INFO_REQUESTED and not clean_reason:
        raise ReferralValidationError("Specify what additional information is requested.")

    ref, _ = _load_scoped_referral(
        session,
        user=user,
        referral_id=referral_id,
        required_side="receiving",
        for_update=True,
    )
    decision_action_labels = {
        ReferralDecision.ACCEPTED: "accept or approve",
        ReferralDecision.REJECTED: "reject",
        ReferralDecision.ADDITIONAL_INFO_REQUESTED: "request additional information for",
    }
    assert_not_referral_creator_for_receiving_action(
        ref,
        user,
        decision_action_labels[payload.decision],
    )
    target_status = {
        ReferralDecision.ACCEPTED: ReferralStatus.ACCEPTED,
        ReferralDecision.REJECTED: ReferralStatus.REJECTED,
        ReferralDecision.ADDITIONAL_INFO_REQUESTED: ReferralStatus.ADDITIONAL_INFO_REQUESTED,
    }[payload.decision]
    validate_referral_transition(ref.status, target_status)

    now = datetime.now(timezone.utc)
    ref.status = target_status
    active_attempt = next((a for a in ref.destination_attempts if a.is_active_attempt), None)
    if active_attempt is not None:
        if payload.decision == ReferralDecision.ACCEPTED:
            active_attempt.status = DestinationAttemptStatus.ACCEPTED
            active_attempt.decided_at = now
        elif payload.decision == ReferralDecision.REJECTED:
            active_attempt.status = DestinationAttemptStatus.REJECTED
            active_attempt.decided_at = now
            active_attempt.change_reason = clean_reason
            active_attempt.is_active_attempt = False
        else:
            active_attempt.status = DestinationAttemptStatus.ADDITIONAL_INFO_REQUESTED

    assert ref.current_receiving_hospital_id is not None
    # Snapshot verified receiving resources at decision time for audit traceability
    resources = list(
        session.scalars(
            select(HospitalResource)
            .where(
                HospitalResource.hospital_id == ref.current_receiving_hospital_id,
                HospitalResource.is_active.is_(True),
            )
        ).all()
    )
    resource_snapshot = {
        "captured_at": now.isoformat(),
        "resources": [
            {
                "name": r.name,
                "type": r.resource_type.value,
                "availability": r.availability_status.value,
                "verification": r.verification_status.value,
                "available_capacity": r.available_capacity,
            }
            for r in resources[:25]
        ],
    }

    resp = ReferralResponse(
        referral_id=ref.id,
        destination_attempt_id=active_attempt.id if active_attempt else None,
        hospital_id=ref.current_receiving_hospital_id,
        responder_user_id=user.id,
        decision=payload.decision,
        reason=clean_reason,
        requested_information=payload.requested_information,
        verified_resources_snapshot=resource_snapshot,
        responded_at=now,
    )
    session.add(resp)

    recv_code = ref.current_receiving_hospital.code if ref.current_receiving_hospital else "Receiving Hospital"
    notif_event = {
        ReferralDecision.ACCEPTED: ("REFERRAL_ACCEPTED", f"Referral {ref.referral_code} accepted by {recv_code}"),
        ReferralDecision.REJECTED: ("REFERRAL_REJECTED", f"Referral {ref.referral_code} declined by {recv_code}"),
        ReferralDecision.ADDITIONAL_INFO_REQUESTED: (
            "ADDITIONAL_INFO_REQUESTED",
            f"Additional info requested for {ref.referral_code}",
        ),
    }[payload.decision]
    create_workflow_notification(
        session,
        notification_type=notif_event[0],
        title=notif_event[1],
        message=f"{recv_code} recorded {payload.decision.value} on referral {ref.referral_code}.",
        hospital_id=ref.referring_hospital_id,
        referral_id=ref.id,
        settings=settings,
    )

    record_audit_log(
        session,
        actor_user_id=user.id,
        hospital_id=ref.current_receiving_hospital_id,
        action=f"REFERRAL_{payload.decision.value}",
        resource_type="referral",
        resource_id=str(ref.id),
        details={"referral_code": ref.referral_code, "has_reason": bool(clean_reason)},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    loaded, _ = _load_scoped_referral(session, user=user, referral_id=ref.id)
    return _serialize_referral_detail(session, user=user, ref=loaded)


def provide_additional_info(
    session: Session,
    *,
    user: User,
    referral_id: uuid.UUID,
    payload: ReferringProvideInfoRequest,
    settings: Settings | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> ReferralDetailResponse:
    """Allow a referring-hospital liaison to answer a receiving hospital's request for clarification."""
    ref, _ = _load_scoped_referral(
        session,
        user=user,
        referral_id=referral_id,
        required_side="referring",
        for_update=True,
    )
    if ref.status != ReferralStatus.ADDITIONAL_INFO_REQUESTED:
        raise ReferralConflictError(
            "Additional clarification can only be submitted when status is ADDITIONAL_INFO_REQUESTED."
        )

    validate_referral_transition(ref.status, ReferralStatus.RECEIVING_HOSPITAL_REVIEW)
    ref.status = ReferralStatus.RECEIVING_HOSPITAL_REVIEW
    active_attempt = next((a for a in ref.destination_attempts if a.is_active_attempt), None)
    if active_attempt is not None:
        active_attempt.status = DestinationAttemptStatus.UNDER_REVIEW

    resp = ReferralResponse(
        referral_id=ref.id,
        destination_attempt_id=active_attempt.id if active_attempt else None,
        hospital_id=ref.referring_hospital_id,
        responder_user_id=user.id,
        decision=ReferralDecision.INFO_PROVIDED,
        reason=payload.response_note.strip(),
        responded_at=datetime.now(timezone.utc),
    )
    session.add(resp)

    if ref.current_receiving_hospital_id:
        create_workflow_notification(
            session,
            notification_type="ADDITIONAL_INFO_PROVIDED",
            title=f"Clarification received for {ref.referral_code}",
            message=(
                f"{ref.referring_hospital.code} provided additional clinical information for "
                f"referral {ref.referral_code}."
            ),
            hospital_id=ref.current_receiving_hospital_id,
            referral_id=ref.id,
            settings=settings,
        )

    record_audit_log(
        session,
        actor_user_id=user.id,
        hospital_id=ref.referring_hospital_id,
        action="REFERRAL_INFO_PROVIDED",
        resource_type="referral",
        resource_id=str(ref.id),
        details={"referral_code": ref.referral_code},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    loaded, _ = _load_scoped_referral(session, user=user, referral_id=ref.id)
    return _serialize_referral_detail(session, user=user, ref=loaded)


def get_alternative_hospital_candidates(
    session: Session,
    *,
    user: User,
    referral_id: uuid.UUID,
) -> AlternativeMatchResponse:
    """Identify alternative suitable hospitals reusing Phase 9 verified resource matching."""
    ref, _ = _load_scoped_referral(
        session,
        user=user,
        referral_id=referral_id,
        required_side="referring",
    )
    excluded = sorted({att.receiving_hospital_id for att in ref.destination_attempts} | {ref.referring_hospital_id})

    latest_rejection = next(
        (
            r.reason
            for r in sorted(ref.responses, key=lambda x: x.responded_at, reverse=True)
            if r.decision in {ReferralDecision.REJECTED, ReferralDecision.ADDITIONAL_INFO_REQUESTED} and r.reason
        ),
        None,
    )
    reason_summary = (
        latest_rejection
        or f"Alternative hospital evaluation initiated during {ref.status.value} stage."
    )

    match_res = match_hospitals_for_referral(
        session,
        user=user,
        payload=HospitalMatchRequest(
            draft_id=ref.draft_id,
            referring_hospital_id=ref.referring_hospital_id,
            required_specialty_id=ref.required_specialty_id,
            urgency_level=ref.urgency_level,
            exclude_hospital_ids=excluded,
            include_unsuitable=True,
        ),
    )

    return AlternativeMatchResponse(
        referral_id=ref.id,
        referral_code=ref.referral_code,
        current_status=ref.status,
        prior_attempts_count=len(ref.destination_attempts),
        excluded_hospital_ids=excluded,
        reason_for_alternative=reason_summary,
        matching=match_res,
    )


def reroute_referral_to_alternative_hospital(
    session: Session,
    *,
    user: User,
    referral_id: uuid.UUID,
    payload: ReferralRerouteRequest,
    settings: Settings | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> ReferralDetailResponse:
    """Safely reroute a referral to a confirmed alternative hospital, preserving full attempt history."""
    if not payload.confirm_reroute:
        raise ReferralValidationError("Explicit human confirmation (confirm_reroute=true) is required.")

    ref, _ = _load_scoped_referral(
        session,
        user=user,
        referral_id=referral_id,
        required_side="referring",
        for_update=True,
    )
    if ref.status not in {
        ReferralStatus.REJECTED,
        ReferralStatus.ALTERNATIVE_COORDINATION,
        ReferralStatus.ADDITIONAL_INFO_REQUESTED,
        ReferralStatus.REFERRAL_SUBMITTED,
    }:
        raise ReferralConflictError(
            f"Cannot reroute referral while in status '{ref.status.value}'."
        )

    if payload.new_destination_hospital_id == ref.referring_hospital_id:
        raise ReferralValidationError("Alternative destination cannot be the referring hospital.")

    if payload.new_destination_hospital_id == ref.current_receiving_hospital_id:
        raise ReferralValidationError("Select a different hospital than the current destination.")

    already_rejected = any(
        att.receiving_hospital_id == payload.new_destination_hospital_id
        and att.status == DestinationAttemptStatus.REJECTED
        for att in ref.destination_attempts
    )
    if already_rejected:
        raise ReferralConflictError("Selected hospital already rejected this referral.")

    new_dest = session.get(Hospital, payload.new_destination_hospital_id)
    if new_dest is None or not new_dest.is_active:
        raise ReferralValidationError("Selected alternative hospital does not exist or is inactive.")

    now = datetime.now(timezone.utc)
    clean_reason = payload.change_reason.strip()
    next_attempt_num = max((a.attempt_number for a in ref.destination_attempts), default=0) + 1

    # Deactivate any currently active attempt BEFORE flushing new active attempt to satisfy unique index.
    for att in ref.destination_attempts:
        if att.is_active_attempt:
            att.is_active_attempt = False
            if att.status in {
                DestinationAttemptStatus.PROPOSED,
                DestinationAttemptStatus.SUBMITTED,
                DestinationAttemptStatus.UNDER_REVIEW,
                DestinationAttemptStatus.ADDITIONAL_INFO_REQUESTED,
            }:
                att.status = DestinationAttemptStatus.SUPERSEDED
            att.decided_at = att.decided_at or now
            att.change_reason = att.change_reason or clean_reason

    session.flush()

    prev_hosp_id = ref.current_receiving_hospital_id
    new_attempt = ReferralDestinationAttempt(
        referral_id=ref.id,
        receiving_hospital_id=new_dest.id,
        attempt_number=next_attempt_num,
        status=DestinationAttemptStatus.SUBMITTED,
        initiated_by_user_id=user.id,
        match_score=Decimal(str(round(payload.match_score, 2))) if payload.match_score is not None else None,
        match_rationale=payload.match_rationale,
        change_reason=clean_reason,
        is_active_attempt=True,
        submitted_at=now,
    )
    session.add(new_attempt)

    ref.current_receiving_hospital_id = new_dest.id
    ref.status = ReferralStatus.REFERRAL_SUBMITTED
    if ref.draft is not None:
        ref.draft.destination_hospital_id = new_dest.id

    create_workflow_notification(
        session,
        notification_type="ALTERNATIVE_HOSPITAL_PROPOSED",
        title=f"Referral {ref.referral_code} rerouted to {new_dest.code}",
        message=f"Alternative coordination selected {new_dest.code} (attempt #{next_attempt_num}).",
        hospital_id=ref.referring_hospital_id,
        referral_id=ref.id,
        settings=settings,
    )
    create_workflow_notification(
        session,
        notification_type="REFERRAL_SUBMITTED",
        title=f"Incoming referral {ref.referral_code}",
        message=(
            f"Incoming {ref.urgency_level.value} referral {ref.referral_code} routed from "
            f"{ref.referring_hospital.code}."
        ),
        hospital_id=new_dest.id,
        referral_id=ref.id,
        settings=settings,
    )

    record_audit_log(
        session,
        actor_user_id=user.id,
        hospital_id=ref.referring_hospital_id,
        action="REFERRAL_REROUTED",
        resource_type="referral",
        resource_id=str(ref.id),
        details={
            "referral_code": ref.referral_code,
            "previous_hospital_id": str(prev_hosp_id) if prev_hosp_id else None,
            "new_hospital_id": str(new_dest.id),
            "new_hospital_code": new_dest.code,
            "attempt_number": next_attempt_num,
            "change_reason": clean_reason,
        },
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    loaded, _ = _load_scoped_referral(session, user=user, referral_id=ref.id)
    return _serialize_referral_detail(session, user=user, ref=loaded)


def cancel_referral(
    session: Session,
    *,
    user: User,
    referral_id: uuid.UUID,
    payload: ReferralCancelRequest,
    settings: Settings | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> ReferralDetailResponse:
    """Cancel an active non-terminal referral by an authorized referring-hospital liaison."""
    ref, _ = _load_scoped_referral(
        session,
        user=user,
        referral_id=referral_id,
        required_side="referring",
        for_update=True,
    )
    validate_referral_transition(ref.status, ReferralStatus.CANCELLED)

    now = datetime.now(timezone.utc)
    clean_reason = payload.reason.strip()
    ref.status = ReferralStatus.CANCELLED
    for att in ref.destination_attempts:
        if att.is_active_attempt:
            att.is_active_attempt = False
            att.status = DestinationAttemptStatus.WITHDRAWN
            att.decided_at = now
            att.change_reason = clean_reason

    session.add(
        ReferralResponse(
            referral_id=ref.id,
            hospital_id=ref.referring_hospital_id,
            responder_user_id=user.id,
            decision=ReferralDecision.NOTE,
            reason=f"Cancelled by referring liaison: {clean_reason}",
            responded_at=now,
        )
    )

    if ref.current_receiving_hospital_id:
        create_workflow_notification(
            session,
            notification_type="REFERRAL_CANCELLED",
            title=f"Referral {ref.referral_code} cancelled",
            message=f"{ref.referring_hospital.code} withdrew referral {ref.referral_code}.",
            hospital_id=ref.current_receiving_hospital_id,
            referral_id=ref.id,
            settings=settings,
        )

    record_audit_log(
        session,
        actor_user_id=user.id,
        hospital_id=ref.referring_hospital_id,
        action="REFERRAL_CANCELLED",
        resource_type="referral",
        resource_id=str(ref.id),
        details={"referral_code": ref.referral_code},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    loaded, _ = _load_scoped_referral(session, user=user, referral_id=ref.id)
    return _serialize_referral_detail(session, user=user, ref=loaded)
