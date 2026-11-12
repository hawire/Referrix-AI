"""Tests for database configuration, all 17 ORM models, relationships, and constraints."""

from datetime import datetime, timezone
import uuid

from fastapi import HTTPException
import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.session import (
    DatabaseNotConfiguredError,
    dispose_engine,
    get_db,
    get_session_factory,
    transaction_scope,
)
from app.models import (
    Appointment,
    AppointmentStatus,
    AuditLog,
    Conversation,
    ConversationMessage,
    ConversationStatus,
    DataOrigin,
    DestinationAttemptStatus,
    Hospital,
    HospitalDepartment,
    HospitalLiaisonAssignment,
    HospitalResource,
    LiaisonRole,
    MessageRole,
    Notification,
    Referral,
    ReferralDecision,
    ReferralDestinationAttempt,
    ReferralDocument,
    ReferralDraft,
    ReferralResponse,
    ReferralStatus,
    ResourceAvailabilityStatus,
    ResourceType,
    Specialty,
    Transfer,
    TransferStatus,
    UrgencyLevel,
    User,
    UserRole,
    VerificationStatus,
)


def _create_base_entities(session: Session) -> tuple[Hospital, Hospital, Specialty, User, User]:
    """Create two synthetic test hospitals, a specialty, and two liaison users."""
    referring_hospital = Hospital(
        code="TEST-REF-HOSP",
        name="Synthetic Referring Test Hospital",
        city="Gondar",
        region="Amhara",
        data_origin=DataOrigin.ADMIN_REGISTERED,
    )
    receiving_hospital = Hospital(
        code="TEST-REC-HOSP",
        name="Synthetic Receiving Test Hospital",
        city="Bahir Dar",
        region="Amhara",
        data_origin=DataOrigin.ADMIN_REGISTERED,
    )
    specialty = Specialty(
        code="CARDIO-TEST",
        name="Cardiology Test",
        category="Internal Medicine",
    )
    session.add_all([referring_hospital, receiving_hospital, specialty])
    session.flush()

    referring_user = User(
        email="referring.test@referrix.local",
        full_name="Test Referring Liaison",
        hashed_password="placeholder-hash-phase-2",
        role=UserRole.REFERRING_LIAISON,
        primary_hospital_id=referring_hospital.id,
    )
    receiving_user = User(
        email="receiving.test@referrix.local",
        full_name="Test Receiving Liaison",
        hashed_password="placeholder-hash-phase-2",
        role=UserRole.RECEIVING_LIAISON,
        primary_hospital_id=receiving_hospital.id,
    )
    session.add_all([referring_user, receiving_user])
    session.flush()
    return referring_hospital, receiving_hospital, specialty, referring_user, receiving_user


def test_database_settings_and_unconfigured_guard() -> None:
    """Verify Settings database detection and graceful unconfigured errors."""
    unconfigured = Settings(_env_file=None, DATABASE_URL=None)
    assert unconfigured.is_database_configured is False

    blank = Settings(_env_file=None, DATABASE_URL="   ")
    assert blank.is_database_configured is False

    configured = Settings(
        _env_file=None,
        DATABASE_URL="postgresql+psycopg://user:pw@localhost:5433/referrix_ai",
    )
    assert configured.is_database_configured is True

    with pytest.raises(DatabaseNotConfiguredError):
        get_session_factory(unconfigured)


def test_get_db_raises_503_when_database_not_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify FastAPI get_db dependency returns HTTP 503 when DATABASE_URL is missing."""
    dispose_engine()
    monkeypatch.setattr(
        "app.db.session.get_settings",
        lambda: Settings(_env_file=None, DATABASE_URL=None),
    )
    gen = get_db()
    with pytest.raises(HTTPException) as exc_info:
        next(gen)
    assert exc_info.value.status_code == 503


def test_transaction_scope_rolls_back_on_error(db_session: Session) -> None:
    """Verify transaction_scope rolls back uncommitted changes when an error occurs."""
    with pytest.raises(RuntimeError):
        with transaction_scope(db_session):
            db_session.add(
                Hospital(
                    code="ROLLBACK-HOSP",
                    name="Rollback Test Hospital",
                    city="Addis Ababa",
                )
            )
            raise RuntimeError("Simulated failure")

    assert db_session.query(Hospital).filter_by(code="ROLLBACK-HOSP").first() is None


def test_all_17_tables_exist_after_alembic_migration(test_engine) -> None:
    """Verify Alembic created all 17 expected tables in PostgreSQL."""
    inspector = inspect(test_engine)
    table_names = set(inspector.get_table_names())
    expected_tables = {
        "hospitals",
        "users",
        "hospital_departments",
        "specialties",
        "hospital_resources",
        "hospital_liaison_assignments",
        "conversations",
        "conversation_messages",
        "referral_drafts",
        "referrals",
        "referral_destination_attempts",
        "referral_documents",
        "referral_responses",
        "appointments",
        "transfers",
        "notifications",
        "audit_logs",
    }
    assert expected_tables.issubset(table_names)


def test_full_domain_model_relationships_and_timezone_timestamps(db_session: Session) -> None:
    """Verify relational navigation across all 17 models with synthetic data."""
    ref_hosp, rec_hosp, specialty, ref_user, rec_user = _create_base_entities(db_session)

    department = HospitalDepartment(
        hospital_id=rec_hosp.id,
        specialty_id=specialty.id,
        name="Cardiac Care Unit",
        code="CCU",
    )
    db_session.add(department)
    db_session.flush()

    resource = HospitalResource(
        hospital_id=rec_hosp.id,
        department_id=department.id,
        specialty_id=specialty.id,
        resource_type=ResourceType.ICU_BED,
        name="Cardiac ICU Bed",
        total_capacity=6,
        available_capacity=2,
        unit="beds",
        availability_status=ResourceAvailabilityStatus.AVAILABLE,
        verification_status=VerificationStatus.VERIFIED,
        is_demo_data=False,
        verified_by_user_id=rec_user.id,
        verified_at=datetime.now(timezone.utc),
    )
    assignment = HospitalLiaisonAssignment(
        user_id=rec_user.id,
        hospital_id=rec_hosp.id,
        department_id=department.id,
        liaison_role=LiaisonRole.RECEIVING,
        assigned_by_user_id=ref_user.id,
    )
    conversation = Conversation(
        hospital_id=ref_hosp.id,
        liaison_user_id=ref_user.id,
        title="Synthetic Cardiology Referral",
        status=ConversationStatus.ACTIVE,
    )
    db_session.add_all([resource, assignment, conversation])
    db_session.flush()

    msg = ConversationMessage(
        conversation_id=conversation.id,
        sender_user_id=ref_user.id,
        role=MessageRole.USER,
        sequence_number=1,
        content="Synthetic test patient requires cardiology ICU evaluation.",
    )
    draft = ReferralDraft(
        conversation_id=conversation.id,
        referring_hospital_id=ref_hosp.id,
        created_by_user_id=ref_user.id,
        patient_synthetic_ref="SYNTH-PAT-001",
        urgency_level=UrgencyLevel.URGENT,
        required_specialty_id=specialty.id,
        extracted_data={"synthetic": True},
        missing_fields=[],
        validation_errors=[],
        is_validated=True,
    )
    db_session.add_all([msg, draft])
    db_session.flush()

    referral = Referral(
        referral_code="REF-2026-TEST-001",
        draft_id=draft.id,
        conversation_id=conversation.id,
        referring_hospital_id=ref_hosp.id,
        current_receiving_hospital_id=rec_hosp.id,
        created_by_user_id=ref_user.id,
        required_specialty_id=specialty.id,
        status=ReferralStatus.REFERRAL_SUBMITTED,
        urgency_level=UrgencyLevel.URGENT,
        patient_synthetic_ref="SYNTH-PAT-001",
        clinical_summary="Synthetic referral summary for relational verification.",
        submitted_at=datetime.now(timezone.utc),
    )
    db_session.add(referral)
    db_session.flush()

    attempt = ReferralDestinationAttempt(
        referral_id=referral.id,
        receiving_hospital_id=rec_hosp.id,
        attempt_number=1,
        status=DestinationAttemptStatus.SUBMITTED,
        initiated_by_user_id=ref_user.id,
        is_active_attempt=True,
    )
    document = ReferralDocument(
        referral_id=referral.id,
        draft_id=draft.id,
        version=1,
        title="Synthetic Clinical Referral Packet",
        structured_content={"patient_ref": "SYNTH-PAT-001"},
        generated_by_user_id=ref_user.id,
    )
    db_session.add_all([attempt, document])
    db_session.flush()

    response = ReferralResponse(
        referral_id=referral.id,
        destination_attempt_id=attempt.id,
        hospital_id=rec_hosp.id,
        responder_user_id=rec_user.id,
        decision=ReferralDecision.ACCEPTED,
        reason="Verified cardiac ICU capacity available.",
    )
    appointment = Appointment(
        referral_id=referral.id,
        hospital_id=rec_hosp.id,
        department_id=department.id,
        confirmed_by_user_id=rec_user.id,
        scheduled_start=datetime.now(timezone.utc),
        status=AppointmentStatus.CONFIRMED,
    )
    transfer = Transfer(
        referral_id=referral.id,
        from_hospital_id=ref_hosp.id,
        to_hospital_id=rec_hosp.id,
        coordinated_by_user_id=ref_user.id,
        handover_received_by_user_id=rec_user.id,
        transport_mode="ALS_AMBULANCE",
        status=TransferStatus.PLANNED,
    )
    notification = Notification(
        recipient_user_id=rec_user.id,
        hospital_id=rec_hosp.id,
        referral_id=referral.id,
        notification_type="REFERRAL_SUBMITTED",
        title="New Synthetic Referral",
        message="Incoming synthetic referral packet awaiting review.",
    )
    audit = AuditLog(
        actor_user_id=ref_user.id,
        hospital_id=ref_hosp.id,
        action="REFERRAL_SUBMITTED",
        resource_type="referral",
        resource_id=str(referral.id),
        details={"referral_code": referral.referral_code},
    )
    db_session.add_all([response, appointment, transfer, notification, audit])
    db_session.commit()
    db_session.refresh(referral)

    assert referral.created_at.tzinfo is not None
    assert referral.referring_hospital.code == "TEST-REF-HOSP"
    assert referral.current_receiving_hospital is not None
    assert referral.current_receiving_hospital.code == "TEST-REC-HOSP"
    assert len(referral.destination_attempts) == 1
    assert len(referral.documents) == 1
    assert len(referral.responses) == 1
    assert len(referral.appointments) == 1
    assert len(referral.transfers) == 1
    assert len(referral.notifications) == 1
    assert len(rec_hosp.resources) == 1
    assert rec_hosp.resources[0].verification_status == VerificationStatus.VERIFIED
    assert len(conversation.messages) == 1
    assert conversation.referral_draft is not None
    assert len(rec_user.liaison_assignments) == 1


def test_unique_constraints_enforce_integrity(db_session: Session) -> None:
    """Verify unique constraints on hospitals, departments, messages, and active attempts."""
    ref_hosp, rec_hosp, _, ref_user, _ = _create_base_entities(db_session)
    db_session.commit()

    # Duplicate hospital code
    db_session.add(Hospital(code="TEST-REF-HOSP", name="Different Name", city="Gondar"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Duplicate department name within same hospital
    db_session.add(HospitalDepartment(hospital_id=rec_hosp.id, name="ICU"))
    db_session.commit()
    db_session.add(HospitalDepartment(hospital_id=rec_hosp.id, name="ICU"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Duplicate sequence number within same conversation
    conv = Conversation(hospital_id=ref_hosp.id, liaison_user_id=ref_user.id)
    db_session.add(conv)
    db_session.flush()
    db_session.add(
        ConversationMessage(
            conversation_id=conv.id,
            role=MessageRole.USER,
            sequence_number=1,
            content="First turn",
        )
    )
    db_session.commit()
    db_session.add(
        ConversationMessage(
            conversation_id=conv.id,
            role=MessageRole.ASSISTANT,
            sequence_number=1,
            content="Duplicate sequence",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Partial unique index: at most one active destination attempt per referral
    referral = Referral(
        referral_code="REF-UNIQUE-ATTEMPT",
        referring_hospital_id=ref_hosp.id,
        current_receiving_hospital_id=rec_hosp.id,
        created_by_user_id=ref_user.id,
        patient_synthetic_ref="SYNTH-PAT-002",
        clinical_summary="Synthetic summary",
    )
    db_session.add(referral)
    db_session.flush()
    db_session.add(
        ReferralDestinationAttempt(
            referral_id=referral.id,
            receiving_hospital_id=rec_hosp.id,
            attempt_number=1,
            is_active_attempt=True,
        )
    )
    db_session.commit()
    db_session.add(
        ReferralDestinationAttempt(
            referral_id=referral.id,
            receiving_hospital_id=rec_hosp.id,
            attempt_number=2,
            is_active_attempt=True,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_foreign_key_and_check_constraints(db_session: Session) -> None:
    """Verify foreign key enforcement and domain check constraints in PostgreSQL."""
    # Invalid hospital_id foreign key
    db_session.add(HospitalDepartment(hospital_id=uuid.uuid4(), name="Orphan Dept"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    hosp = Hospital(code="CHK-HOSP", name="Check Constraint Hospital", city="Gondar")
    db_session.add(hosp)
    db_session.flush()

    # Resource available_capacity exceeding total_capacity violates check constraint
    db_session.add(
        HospitalResource(
            hospital_id=hosp.id,
            resource_type=ResourceType.BED,
            name="General Bed",
            total_capacity=4,
            available_capacity=5,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Document without referral_id or draft_id violates check constraint
    db_session.add(
        ReferralDocument(
            referral_id=None,
            draft_id=None,
            version=1,
            title="Orphan Document",
            structured_content={},
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Notification without recipient_user_id or hospital_id violates check constraint
    db_session.add(
        Notification(
            recipient_user_id=None,
            hospital_id=None,
            notification_type="TEST",
            title="Orphan Alert",
            message="Missing target",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
