"""Hospital-scoped Referring and Receiving Liaison dashboard aggregation services."""

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.enums import DestinationAttemptStatus, LiaisonRole, ReferralStatus
from app.models.hospital import Hospital
from app.models.referral import Referral, ReferralDestinationAttempt
from app.models.user import User
from app.schemas.auth import HospitalSummary, LiaisonAssignmentResponse, UserProfileResponse
from app.schemas.liaison_dashboard import (
    ReceivingDashboardResponse,
    ReceivingDashboardStats,
    ReferralActivityItem,
    ReferralStatusCount,
    ReferringDashboardResponse,
    ReferringDashboardStats,
)
from app.services.hospital_scope_service import (
    LiaisonScopeForbiddenError,
    resolve_authorized_hospital_scope,
)

REFERRING_PENDING_STATUSES: frozenset[ReferralStatus] = frozenset(
    {
        ReferralStatus.CONVERSATION_STARTED,
        ReferralStatus.INFORMATION_COLLECTION,
        ReferralStatus.INFORMATION_VALIDATION,
        ReferralStatus.REFERRAL_DRAFT,
        ReferralStatus.DOCUMENT_GENERATION,
        ReferralStatus.DOCUMENT_PREVIEW,
        ReferralStatus.HOSPITAL_MATCHING,
        ReferralStatus.LIAISON_CONFIRMATION,
        ReferralStatus.REFERRAL_SUBMITTED,
        ReferralStatus.RECEIVING_HOSPITAL_REVIEW,
        ReferralStatus.ADDITIONAL_INFO_REQUESTED,
        ReferralStatus.ALTERNATIVE_COORDINATION,
    }
)

RECEIVING_PENDING_STATUSES: frozenset[ReferralStatus] = frozenset(
    {
        ReferralStatus.REFERRAL_SUBMITTED,
        ReferralStatus.RECEIVING_HOSPITAL_REVIEW,
        ReferralStatus.ADDITIONAL_INFO_REQUESTED,
    }
)

ACCEPTED_IN_PROGRESS_STATUSES: frozenset[ReferralStatus] = frozenset(
    {
        ReferralStatus.ACCEPTED,
        ReferralStatus.APPOINTMENT_CONFIRMED,
        ReferralStatus.TRANSFER_COORDINATED,
        ReferralStatus.HANDOVER,
    }
)

RECEIVING_VISIBLE_STATUSES: tuple[ReferralStatus, ...] = (
    ReferralStatus.REFERRAL_SUBMITTED,
    ReferralStatus.RECEIVING_HOSPITAL_REVIEW,
    ReferralStatus.ADDITIONAL_INFO_REQUESTED,
    ReferralStatus.ACCEPTED,
    ReferralStatus.REJECTED,
    ReferralStatus.APPOINTMENT_CONFIRMED,
    ReferralStatus.TRANSFER_COORDINATED,
    ReferralStatus.HANDOVER,
    ReferralStatus.COMPLETED,
    ReferralStatus.CANCELLED,
)

STATUS_LABELS: dict[ReferralStatus, str] = {
    ReferralStatus.CONVERSATION_STARTED: "Conversation Started",
    ReferralStatus.INFORMATION_COLLECTION: "Collecting Information",
    ReferralStatus.INFORMATION_VALIDATION: "Validating Details",
    ReferralStatus.REFERRAL_DRAFT: "Referral Draft",
    ReferralStatus.DOCUMENT_GENERATION: "Generating Document",
    ReferralStatus.DOCUMENT_PREVIEW: "Document Preview",
    ReferralStatus.HOSPITAL_MATCHING: "Matching Hospitals",
    ReferralStatus.LIAISON_CONFIRMATION: "Awaiting Liaison Confirmation",
    ReferralStatus.REFERRAL_SUBMITTED: "Submitted",
    ReferralStatus.RECEIVING_HOSPITAL_REVIEW: "Under Review",
    ReferralStatus.ACCEPTED: "Accepted",
    ReferralStatus.REJECTED: "Rejected",
    ReferralStatus.ADDITIONAL_INFO_REQUESTED: "Additional Info Requested",
    ReferralStatus.ALTERNATIVE_COORDINATION: "Alternative Coordination",
    ReferralStatus.APPOINTMENT_CONFIRMED: "Appointment Confirmed",
    ReferralStatus.TRANSFER_COORDINATED: "Transfer Coordinated",
    ReferralStatus.HANDOVER: "Handover",
    ReferralStatus.COMPLETED: "Completed",
    ReferralStatus.CANCELLED: "Cancelled",
}


def _build_status_distribution(counts_by_status: dict[ReferralStatus, int]) -> list[ReferralStatusCount]:
    """Build deterministic ordered status distribution for non-zero referral statuses."""
    items: list[ReferralStatusCount] = []
    for status_enum in ReferralStatus:
        cnt = counts_by_status.get(status_enum, 0)
        if cnt > 0:
            items.append(
                ReferralStatusCount(
                    status=status_enum,
                    label=STATUS_LABELS.get(status_enum, status_enum.value),
                    count=cnt,
                )
            )
    return items


def _serialize_activity_item(
    referral: Referral,
    *,
    counterpart: Hospital | None,
) -> ReferralActivityItem:
    """Serialize a scoped Referral ORM row into a safe dashboard activity item."""
    return ReferralActivityItem(
        id=referral.id,
        referral_code=referral.referral_code,
        status=referral.status,
        urgency_level=referral.urgency_level,
        counterpart_hospital=HospitalSummary.model_validate(counterpart) if counterpart else None,
        required_specialty_name=(
            referral.required_specialty.name if referral.required_specialty is not None else None
        ),
        submitted_at=referral.submitted_at,
        completed_at=referral.completed_at,
        created_at=referral.created_at,
        updated_at=referral.updated_at,
        is_demo_data=referral.is_demo_data,
    )


def get_referring_dashboard(
    session: Session,
    *,
    user: User,
    requested_hospital_id: uuid.UUID | None = None,
    recent_limit: int = 10,
) -> ReferringDashboardResponse:
    """Aggregate Referring Liaison dashboard metrics strictly scoped to authorized hospital."""
    selected_hospital, active_assignments = resolve_authorized_hospital_scope(
        session,
        user=user,
        required_role=LiaisonRole.REFERRING,
        requested_hospital_id=requested_hospital_id,
    )

    grouped_rows = session.execute(
        select(Referral.status, func.count(Referral.id))
        .where(Referral.referring_hospital_id == selected_hospital.id)
        .group_by(Referral.status)
    ).all()
    counts_by_status: dict[ReferralStatus, int] = {
        row_status: int(cnt) for row_status, cnt in grouped_rows
    }

    total = sum(counts_by_status.values())
    pending = sum(counts_by_status.get(s, 0) for s in REFERRING_PENDING_STATUSES)
    accepted = sum(counts_by_status.get(s, 0) for s in ACCEPTED_IN_PROGRESS_STATUSES)
    rejected = counts_by_status.get(ReferralStatus.REJECTED, 0)
    completed = counts_by_status.get(ReferralStatus.COMPLETED, 0)
    cancelled = counts_by_status.get(ReferralStatus.CANCELLED, 0)

    recent_rows = list(
        session.scalars(
            select(Referral)
            .options(
                selectinload(Referral.current_receiving_hospital),
                selectinload(Referral.required_specialty),
            )
            .where(Referral.referring_hospital_id == selected_hospital.id)
            .order_by(
                func.coalesce(Referral.submitted_at, Referral.updated_at, Referral.created_at).desc(),
                Referral.created_at.desc(),
            )
            .limit(recent_limit)
        ).all()
    )

    notice = (
        None
        if total > 0
        else (
            f"No referrals have been initiated from {selected_hospital.name} yet. "
            "Outgoing referral statistics and activity will populate here once referral coordination workflows begin."
        )
    )

    return ReferringDashboardResponse(
        liaison=UserProfileResponse.model_validate(user),
        selected_hospital=HospitalSummary.model_validate(selected_hospital),
        active_assignments=[LiaisonAssignmentResponse.model_validate(a) for a in active_assignments],
        stats=ReferringDashboardStats(
            total_referrals=total,
            pending_referrals=pending,
            accepted_referrals=accepted,
            rejected_referrals=rejected,
            completed_referrals=completed,
            cancelled_referrals=cancelled,
        ),
        status_distribution=_build_status_distribution(counts_by_status),
        recent_activity=[
            _serialize_activity_item(item, counterpart=item.current_receiving_hospital)
            for item in recent_rows
        ],
        referral_data_available=total > 0,
        availability_notice=notice,
    )


def get_receiving_dashboard(
    session: Session,
    *,
    user: User,
    requested_hospital_id: uuid.UUID | None = None,
    recent_limit: int = 10,
) -> ReceivingDashboardResponse:
    """Aggregate Receiving Liaison dashboard metrics strictly scoped to authorized hospital."""
    selected_hospital, active_assignments = resolve_authorized_hospital_scope(
        session,
        user=user,
        required_role=LiaisonRole.RECEIVING,
        requested_hospital_id=requested_hospital_id,
    )

    grouped_rows = session.execute(
        select(Referral.status, func.count(Referral.id))
        .where(
            Referral.current_receiving_hospital_id == selected_hospital.id,
            Referral.status.in_(RECEIVING_VISIBLE_STATUSES),
        )
        .group_by(Referral.status)
    ).all()
    counts_by_status: dict[ReferralStatus, int] = {
        row_status: int(cnt) for row_status, cnt in grouped_rows
    }

    # Include referrals previously rejected at this receiving hospital and later re-routed elsewhere.
    historical_rerouted_rejections = int(
        session.scalar(
            select(func.count(func.distinct(ReferralDestinationAttempt.referral_id)))
            .join(Referral, Referral.id == ReferralDestinationAttempt.referral_id)
            .where(
                ReferralDestinationAttempt.receiving_hospital_id == selected_hospital.id,
                ReferralDestinationAttempt.status == DestinationAttemptStatus.REJECTED,
                or_(
                    Referral.current_receiving_hospital_id.is_(None),
                    Referral.current_receiving_hospital_id != selected_hospital.id,
                ),
            )
        )
        or 0
    )

    if historical_rerouted_rejections > 0:
        counts_by_status[ReferralStatus.REJECTED] = (
            counts_by_status.get(ReferralStatus.REJECTED, 0) + historical_rerouted_rejections
        )

    total = sum(counts_by_status.values())
    pending = sum(counts_by_status.get(s, 0) for s in RECEIVING_PENDING_STATUSES)
    accepted = sum(counts_by_status.get(s, 0) for s in ACCEPTED_IN_PROGRESS_STATUSES)
    rejected = counts_by_status.get(ReferralStatus.REJECTED, 0)
    completed = counts_by_status.get(ReferralStatus.COMPLETED, 0)
    cancelled = counts_by_status.get(ReferralStatus.CANCELLED, 0)

    recent_rows = list(
        session.scalars(
            select(Referral)
            .options(
                selectinload(Referral.referring_hospital),
                selectinload(Referral.required_specialty),
            )
            .where(
                Referral.current_receiving_hospital_id == selected_hospital.id,
                Referral.status.in_(RECEIVING_VISIBLE_STATUSES),
            )
            .order_by(
                func.coalesce(Referral.submitted_at, Referral.updated_at, Referral.created_at).desc(),
                Referral.created_at.desc(),
            )
            .limit(recent_limit)
        ).all()
    )

    notice = (
        None
        if total > 0
        else (
            f"No incoming referrals are currently routed to {selected_hospital.name}. "
            "Incoming intake counts and activity will populate here once referrals are submitted to your hospital."
        )
    )

    return ReceivingDashboardResponse(
        liaison=UserProfileResponse.model_validate(user),
        selected_hospital=HospitalSummary.model_validate(selected_hospital),
        active_assignments=[LiaisonAssignmentResponse.model_validate(a) for a in active_assignments],
        stats=ReceivingDashboardStats(
            total_incoming_referrals=total,
            pending_incoming_referrals=pending,
            accepted_referrals=accepted,
            rejected_referrals=rejected,
            completed_referrals=completed,
            cancelled_referrals=cancelled,
        ),
        status_distribution=_build_status_distribution(counts_by_status),
        recent_activity=[
            _serialize_activity_item(item, counterpart=item.referring_hospital)
            for item in recent_rows
        ],
        referral_data_available=total > 0,
        availability_notice=notice,
    )
