"""Phase 12 services for appointment scheduling, patient transfer tracking, and handover."""

from datetime import datetime, timezone
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings
from app.models.coordination import Appointment, Transfer
from app.models.enums import (
    AppointmentStatus,
    ReferralStatus,
    TransferStatus,
    UserRole,
)
from app.models.hospital import HospitalDepartment
from app.models.user import User
from app.schemas.coordination import (
    AppointmentCreateRequest,
    AppointmentResponse,
    AppointmentUpdateRequest,
    TransferCreateRequest,
    TransferResponse,
    TransferUpdateRequest,
)
from app.services.audit_service import record_audit_log
from app.services.notification_service import create_workflow_notification
from app.services.referral_workflow_service import (
    ReferralAccessDeniedError,
    ReferralConflictError,
    ReferralNotFoundError,
    ReferralValidationError,
    _load_scoped_referral,
    assert_not_referral_creator_for_receiving_action,
    serialize_appointment,
    serialize_transfer,
)

ALLOWED_TRANSFER_TRANSITIONS: dict[TransferStatus, frozenset[TransferStatus]] = {
    TransferStatus.PLANNED: frozenset(
        {
            TransferStatus.DISPATCHED,
            TransferStatus.IN_TRANSIT,
            TransferStatus.ARRIVED,
            TransferStatus.CANCELLED,
        }
    ),
    TransferStatus.DISPATCHED: frozenset(
        {
            TransferStatus.IN_TRANSIT,
            TransferStatus.ARRIVED,
            TransferStatus.CANCELLED,
        }
    ),
    TransferStatus.IN_TRANSIT: frozenset(
        {
            TransferStatus.ARRIVED,
            TransferStatus.HANDOVER_COMPLETE,
            TransferStatus.CANCELLED,
        }
    ),
    TransferStatus.ARRIVED: frozenset(
        {
            TransferStatus.HANDOVER_COMPLETE,
            TransferStatus.CANCELLED,
        }
    ),
    TransferStatus.HANDOVER_COMPLETE: frozenset(),
    TransferStatus.CANCELLED: frozenset(),
}

_COORDINATABLE_REFERRAL_STATUSES = frozenset(
    {
        ReferralStatus.ACCEPTED,
        ReferralStatus.APPOINTMENT_CONFIRMED,
        ReferralStatus.TRANSFER_COORDINATED,
        ReferralStatus.HANDOVER,
    }
)


def create_referral_appointment(
    session: Session,
    *,
    user: User,
    referral_id: uuid.UUID,
    payload: AppointmentCreateRequest,
    settings: Settings | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> AppointmentResponse:
    """Propose or confirm an intake appointment for an accepted referral."""
    ref, _ = _load_scoped_referral(
        session,
        user=user,
        referral_id=referral_id,
        required_side="receiving",
        for_update=True,
    )
    assert_not_referral_creator_for_receiving_action(
        ref,
        user,
        "manage receiving appointments for",
    )
    if ref.status not in _COORDINATABLE_REFERRAL_STATUSES:
        raise ReferralConflictError(
            f"Appointments can only be coordinated after acceptance (current status: {ref.status.value})."
        )
    if ref.current_receiving_hospital_id is None:
        raise ReferralValidationError("Referral has no active receiving hospital.")

    if payload.scheduled_end is not None and payload.scheduled_end <= payload.scheduled_start:
        raise ReferralValidationError("Appointment scheduled_end must be after scheduled_start.")

    if payload.department_id is not None:
        dept = session.get(HospitalDepartment, payload.department_id)
        if dept is None or dept.hospital_id != ref.current_receiving_hospital_id:
            raise ReferralValidationError("Selected department does not belong to the receiving hospital.")

    app_status = (
        AppointmentStatus.CONFIRMED if payload.confirm_immediately else AppointmentStatus.SCHEDULED
    )
    appointment = Appointment(
        referral_id=ref.id,
        hospital_id=ref.current_receiving_hospital_id,
        department_id=payload.department_id,
        confirmed_by_user_id=user.id if payload.confirm_immediately else None,
        scheduled_start=payload.scheduled_start,
        scheduled_end=payload.scheduled_end,
        location_details=payload.location_details.strip() if payload.location_details else None,
        attending_clinician=payload.attending_clinician.strip() if payload.attending_clinician else None,
        status=app_status,
        notes=payload.notes.strip() if payload.notes else None,
    )
    session.add(appointment)

    if app_status == AppointmentStatus.CONFIRMED and ref.status == ReferralStatus.ACCEPTED:
        ref.status = ReferralStatus.APPOINTMENT_CONFIRMED

    session.flush()

    recv_code = ref.current_receiving_hospital.code if ref.current_receiving_hospital else "Receiving Hospital"
    notif_type = (
        "APPOINTMENT_CONFIRMED"
        if app_status == AppointmentStatus.CONFIRMED
        else "APPOINTMENT_PROPOSED"
    )
    create_workflow_notification(
        session,
        notification_type=notif_type,
        title=f"Appointment {'confirmed' if app_status == AppointmentStatus.CONFIRMED else 'proposed'} for {ref.referral_code}",
        message=f"{recv_code} scheduled intake appointment for {ref.referral_code}.",
        hospital_id=ref.referring_hospital_id,
        referral_id=ref.id,
        settings=settings,
    )
    record_audit_log(
        session,
        actor_user_id=user.id,
        hospital_id=ref.current_receiving_hospital_id,
        action="APPOINTMENT_CREATED",
        resource_type="appointment",
        resource_id=str(appointment.id),
        details={"referral_code": ref.referral_code, "status": app_status.value},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()

    loaded = session.scalar(
        select(Appointment)
        .options(
            selectinload(Appointment.hospital),
            selectinload(Appointment.department),
            selectinload(Appointment.confirmed_by_user),
        )
        .where(Appointment.id == appointment.id)
    )
    assert loaded is not None
    return serialize_appointment(loaded)


def update_referral_appointment(
    session: Session,
    *,
    user: User,
    referral_id: uuid.UUID,
    appointment_id: uuid.UUID,
    payload: AppointmentUpdateRequest,
    settings: Settings | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> AppointmentResponse:
    """Update appointment schedule, location, clinician, or status within receiving hospital scope."""
    ref, _ = _load_scoped_referral(
        session,
        user=user,
        referral_id=referral_id,
        required_side="receiving",
        for_update=True,
    )
    assert_not_referral_creator_for_receiving_action(
        ref,
        user,
        "manage receiving appointments for",
    )
    appointment = session.scalar(
        select(Appointment)
        .options(
            selectinload(Appointment.hospital),
            selectinload(Appointment.department),
            selectinload(Appointment.confirmed_by_user),
        )
        .where(Appointment.id == appointment_id, Appointment.referral_id == ref.id)
    )
    if appointment is None:
        raise ReferralNotFoundError("Appointment not found.")

    fields_set = payload.model_fields_set
    if "department_id" in fields_set:
        if payload.department_id is not None:
            dept = session.get(HospitalDepartment, payload.department_id)
            if dept is None or dept.hospital_id != appointment.hospital_id:
                raise ReferralValidationError("Selected department does not belong to the receiving hospital.")
        appointment.department_id = payload.department_id
    if "scheduled_start" in fields_set and payload.scheduled_start is not None:
        appointment.scheduled_start = payload.scheduled_start
    if "scheduled_end" in fields_set:
        appointment.scheduled_end = payload.scheduled_end
    if appointment.scheduled_end is not None and appointment.scheduled_end <= appointment.scheduled_start:
        raise ReferralValidationError("Appointment scheduled_end must be after scheduled_start.")
    if "location_details" in fields_set:
        appointment.location_details = payload.location_details.strip() if payload.location_details else None
    if "attending_clinician" in fields_set:
        appointment.attending_clinician = payload.attending_clinician.strip() if payload.attending_clinician else None
    if "notes" in fields_set:
        appointment.notes = payload.notes.strip() if payload.notes else None
    if "status" in fields_set and payload.status is not None:
        appointment.status = payload.status
        if payload.status == AppointmentStatus.CONFIRMED:
            appointment.confirmed_by_user_id = user.id
            if ref.status == ReferralStatus.ACCEPTED:
                ref.status = ReferralStatus.APPOINTMENT_CONFIRMED

    recv_code = appointment.hospital.code if appointment.hospital else "Receiving Hospital"
    create_workflow_notification(
        session,
        notification_type="APPOINTMENT_UPDATED",
        title=f"Appointment updated for {ref.referral_code}",
        message=f"{recv_code} updated appointment status to {appointment.status.value}.",
        hospital_id=ref.referring_hospital_id,
        referral_id=ref.id,
        settings=settings,
    )
    record_audit_log(
        session,
        actor_user_id=user.id,
        hospital_id=appointment.hospital_id,
        action="APPOINTMENT_UPDATED",
        resource_type="appointment",
        resource_id=str(appointment.id),
        details={"referral_code": ref.referral_code, "status": appointment.status.value},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    session.refresh(appointment)
    return serialize_appointment(appointment)


def create_referral_transfer(
    session: Session,
    *,
    user: User,
    referral_id: uuid.UUID,
    payload: TransferCreateRequest,
    settings: Settings | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> TransferResponse:
    """Create a transfer coordination plan for an accepted/scheduled referral."""
    ref, allowed_ids = _load_scoped_referral(
        session,
        user=user,
        referral_id=referral_id,
        required_side="any",
        for_update=True,
    )
    if ref.referring_hospital_id not in allowed_ids:
        assert_not_referral_creator_for_receiving_action(
            ref,
            user,
            "coordinate a receiving-side transfer for",
        )
    if ref.status not in {
        ReferralStatus.ACCEPTED,
        ReferralStatus.APPOINTMENT_CONFIRMED,
        ReferralStatus.TRANSFER_COORDINATED,
    }:
        raise ReferralConflictError(
            f"Transfers can only be coordinated after referral acceptance (current status: {ref.status.value})."
        )
    if ref.current_receiving_hospital_id is None:
        raise ReferralValidationError("Referral has no active receiving hospital.")

    transfer = Transfer(
        referral_id=ref.id,
        from_hospital_id=ref.referring_hospital_id,
        to_hospital_id=ref.current_receiving_hospital_id,
        coordinated_by_user_id=user.id,
        transport_mode=payload.transport_mode.strip(),
        escort_details=payload.escort_details.strip() if payload.escort_details else None,
        handover_notes=payload.handover_notes.strip() if payload.handover_notes else None,
        status=TransferStatus.PLANNED,
    )
    session.add(transfer)

    if ref.status in {ReferralStatus.ACCEPTED, ReferralStatus.APPOINTMENT_CONFIRMED}:
        ref.status = ReferralStatus.TRANSFER_COORDINATED

    session.flush()

    is_referring_side = ref.referring_hospital_id in allowed_ids
    actor_hospital_id = ref.referring_hospital_id if is_referring_side else ref.current_receiving_hospital_id
    target_notify_hospital = (
        ref.current_receiving_hospital_id
        if is_referring_side
        else ref.referring_hospital_id
    )
    create_workflow_notification(
        session,
        notification_type="TRANSFER_STATUS_UPDATED",
        title=f"Transfer planned for {ref.referral_code}",
        message=f"Patient transport planned ({transfer.transport_mode}) for referral {ref.referral_code}.",
        hospital_id=target_notify_hospital,
        referral_id=ref.id,
        settings=settings,
    )
    record_audit_log(
        session,
        actor_user_id=user.id,
        hospital_id=actor_hospital_id,
        action="TRANSFER_COORDINATED",
        resource_type="transfer",
        resource_id=str(transfer.id),
        details={"referral_code": ref.referral_code, "status": TransferStatus.PLANNED.value},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()

    loaded = session.scalar(
        select(Transfer)
        .options(
            selectinload(Transfer.from_hospital),
            selectinload(Transfer.to_hospital),
            selectinload(Transfer.coordinated_by_user),
            selectinload(Transfer.handover_received_by_user),
        )
        .where(Transfer.id == transfer.id)
    )
    assert loaded is not None
    return serialize_transfer(loaded)


def update_referral_transfer(
    session: Session,
    *,
    user: User,
    referral_id: uuid.UUID,
    transfer_id: uuid.UUID,
    payload: TransferUpdateRequest,
    settings: Settings | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> TransferResponse:
    """Advance patient transfer progress, recording timestamps and completing handover."""
    ref, allowed_ids = _load_scoped_referral(
        session,
        user=user,
        referral_id=referral_id,
        required_side="any",
        for_update=True,
    )
    transfer = session.scalar(
        select(Transfer)
        .options(
            selectinload(Transfer.from_hospital),
            selectinload(Transfer.to_hospital),
            selectinload(Transfer.coordinated_by_user),
            selectinload(Transfer.handover_received_by_user),
        )
        .where(Transfer.id == transfer_id, Transfer.referral_id == ref.id)
    )
    if transfer is None:
        raise ReferralNotFoundError("Transfer record not found.")

    if payload.status != transfer.status:
        allowed = ALLOWED_TRANSFER_TRANSITIONS.get(transfer.status, frozenset())
        if payload.status not in allowed:
            raise ReferralConflictError(
                f"Invalid transfer transition from '{transfer.status.value}' to '{payload.status.value}'."
            )

    is_referring_side = ref.referring_hospital_id in allowed_ids
    is_receiving_side = ref.current_receiving_hospital_id in allowed_ids
    if payload.status in {TransferStatus.ARRIVED, TransferStatus.HANDOVER_COMPLETE}:
        if not is_receiving_side:
            raise ReferralAccessDeniedError(
                "Only a liaison at the receiving hospital may confirm patient arrival and handover completion."
            )
        action_label = (
            "confirm patient arrival for"
            if payload.status == TransferStatus.ARRIVED
            else "complete handover for"
        )
        assert_not_referral_creator_for_receiving_action(ref, user, action_label)
    elif not is_referring_side:
        assert_not_referral_creator_for_receiving_action(
            ref,
            user,
            "update receiving-side transfer progress for",
        )

    now = datetime.now(timezone.utc)
    transfer.status = payload.status
    if payload.transport_mode is not None:
        transfer.transport_mode = payload.transport_mode.strip()
    if payload.escort_details is not None:
        transfer.escort_details = payload.escort_details.strip()
    if payload.handover_notes is not None:
        transfer.handover_notes = payload.handover_notes.strip()

    if payload.status in {TransferStatus.DISPATCHED, TransferStatus.IN_TRANSIT} and transfer.departed_at is None:
        transfer.departed_at = now
        if ref.status in {ReferralStatus.ACCEPTED, ReferralStatus.APPOINTMENT_CONFIRMED}:
            ref.status = ReferralStatus.TRANSFER_COORDINATED
    elif payload.status == TransferStatus.ARRIVED:
        transfer.departed_at = transfer.departed_at or now
        transfer.arrived_at = transfer.arrived_at or now
        ref.status = ReferralStatus.HANDOVER
    elif payload.status == TransferStatus.HANDOVER_COMPLETE:
        transfer.departed_at = transfer.departed_at or now
        transfer.arrived_at = transfer.arrived_at or now
        transfer.handover_completed_at = now
        transfer.handover_received_by_user_id = user.id
        ref.status = ReferralStatus.COMPLETED
        ref.completed_at = now

    acting_as_receiving = is_receiving_side and (
        payload.status in {TransferStatus.ARRIVED, TransferStatus.HANDOVER_COMPLETE}
        or not is_referring_side
    )
    actor_hospital_id = (
        ref.current_receiving_hospital_id if acting_as_receiving else ref.referring_hospital_id
    )
    target_notify_hospital = (
        ref.referring_hospital_id if acting_as_receiving else ref.current_receiving_hospital_id
    )
    create_workflow_notification(
        session,
        notification_type="TRANSFER_STATUS_UPDATED",
        title=f"Transfer {payload.status.value.lower().replace('_', ' ')}: {ref.referral_code}",
        message=f"Transfer for referral {ref.referral_code} updated to {payload.status.value}.",
        hospital_id=target_notify_hospital,
        referral_id=ref.id,
        settings=settings,
    )
    record_audit_log(
        session,
        actor_user_id=user.id,
        hospital_id=actor_hospital_id,
        action="TRANSFER_STATUS_UPDATED",
        resource_type="transfer",
        resource_id=str(transfer.id),
        details={"referral_code": ref.referral_code, "status": payload.status.value},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    session.refresh(transfer)
    return serialize_transfer(transfer)
