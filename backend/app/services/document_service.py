"""Phase 8 service for generating, versioning, and securely serving referral A4 PDF documents."""

from datetime import datetime, timezone
import hashlib
from pathlib import Path
from typing import Any
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings, get_settings
from app.models.conversation import ReferralDraft
from app.models.enums import (
    DraftExtractionStatus,
    LiaisonRole,
    ReferralStatus,
    UserRole,
)
from app.models.referral import Referral, ReferralDestinationAttempt, ReferralDocument
from app.models.user import User
from app.schemas.document import (
    ReferralDocumentListResponse,
    ReferralDocumentSummaryResponse,
)
from app.schemas.extraction import (
    ExtractedFieldNode,
    FieldVerificationStatus,
    StructuredReferralData,
)
from app.services.audit_service import record_audit_log
from app.services.hospital_scope_service import (
    LiaisonScopeForbiddenError,
    list_active_role_assignments,
)
from app.utils.pdf_writer import (
    PDFReferralPacketSpec,
    PDFSection,
    PDFSectionField,
    render_referral_packet_pdf,
)


class DocumentNotFoundError(Exception):
    """Raised when a target draft, referral, or generated document cannot be found."""


class DocumentAccessDeniedError(Exception):
    """Raised when the caller lacks hospital-scoped permission for the document operation."""


class DocumentValidationError(Exception):
    """Raised when a referral draft is empty or unsafe path manipulation is detected."""


_VERIFICATION_STATUS_LABELS: dict[FieldVerificationStatus, str] = {
    FieldVerificationStatus.HUMAN_VERIFIED: "Human Verified",
    FieldVerificationStatus.HUMAN_CORRECTED: "Human Corrected",
    FieldVerificationStatus.AI_EXTRACTED: "AI Extracted - Verify",
    FieldVerificationStatus.NEEDS_VERIFICATION: "Needs Verification",
    FieldVerificationStatus.CONFLICTING: "Conflicting - Review",
    FieldVerificationStatus.MISSING: "Not Supplied",
}


def _safe_resolve_under_root(storage_root: Path, relative_path: str) -> Path:
    """Resolve a storage path strictly under storage_root, rejecting traversal attempts."""
    cleaned = relative_path.strip().replace("\\", "/")
    if not cleaned or cleaned.startswith("/") or ".." in Path(cleaned).parts:
        raise DocumentValidationError("Invalid storage path reference.")
    root_resolved = storage_root.resolve()
    candidate = (root_resolved / cleaned).resolve()
    if not candidate.is_relative_to(root_resolved):
        raise DocumentValidationError("Path traversal outside private storage root is forbidden.")
    return candidate


def _format_node_display(node: ExtractedFieldNode, *, override_text: str | None = None) -> tuple[str, str]:
    status_label = _VERIFICATION_STATUS_LABELS.get(
        node.verification_status,
        node.verification_status.value,
    )
    if override_text is not None:
        return override_text, status_label
    if node.verification_status == FieldVerificationStatus.CONFLICTING and node.conflicting_values:
        options = "; ".join(
            f"{c.value} (msg #{','.join(str(s) for s in c.source_message_sequences)})"
            for c in node.conflicting_values
        )
        return f"CONFLICTING VALUES: {options}", status_label
    val = node.value
    if val is None or val == [] or val == "":
        return "Not provided", status_label
    if isinstance(val, list):
        return ", ".join(str(item) for item in val), status_label
    if isinstance(val, dict):
        measured = val.get("value") or val.get("original_text") or ""
        unit = val.get("unit") or ""
        return (f"{measured} {unit}".strip() or "Not provided"), status_label
    return str(val), status_label


def _compute_draft_reference(draft: ReferralDraft, referral: Referral | None) -> str:
    if referral is not None:
        return referral.referral_code
    short = str(draft.id).split("-")[0].upper()
    return f"DRF-{short}"


def _build_pdf_spec(
    *,
    draft: ReferralDraft,
    referral: Referral | None,
    document_version: int,
    document_title: str,
    generated_at: datetime,
    generating_user: User,
) -> PDFReferralPacketSpec:
    structured = StructuredReferralData.model_validate(draft.extracted_data or {})
    ref_code = _compute_draft_reference(draft, referral)

    ref_hosp = draft.referring_hospital
    dest_hosp = (
        referral.current_receiving_hospital
        if referral is not None and referral.current_receiving_hospital is not None
        else draft.destination_hospital
    )
    specialty_name = (
        draft.required_specialty.name
        if draft.required_specialty is not None
        else (structured.referral_details.requested_specialty.value or "Not specified")
    )
    urgency_node = structured.referral_details.urgency_level
    if urgency_node.value:
        if urgency_node.verification_status in {
            FieldVerificationStatus.HUMAN_VERIFIED,
            FieldVerificationStatus.HUMAN_CORRECTED,
        }:
            urgency_label = f"{urgency_node.value} (Verified)"
        else:
            urgency_label = f"{urgency_node.value} (Unverified)"
    else:
        urgency_label = "Not supplied"

    pid = structured.patient_identification
    clin = structured.clinical_presentation
    vit = structured.vital_signs
    inv = structured.investigations_and_treatment
    det = structured.referral_details

    def f(label: str, node: ExtractedFieldNode, *, override_text: str | None = None) -> PDFSectionField:
        text_val, tag = _format_node_display(node, override_text=override_text)
        return PDFSectionField(label=label, value=text_val, status_tag=tag)

    dest_text = (
        f"{dest_hosp.name} ({dest_hosp.code}) - {dest_hosp.city}"
        if dest_hosp is not None
        else "To Be Selected via Hospital Matching"
    )

    sections = (
        PDFSection(
            title="1. Patient Information",
            fields=(
                f("Patient Full Name", pid.patient_full_name),
                f("Patient ID", pid.patient_id),
                f("Age", pid.age),
                f("Date of Birth", pid.date_of_birth),
                f("Sex", pid.sex),
                f("Phone Number", pid.phone_number),
                f("Address", pid.address),
            ),
        ),
        PDFSection(
            title="2. Clinical Presentation & Examination",
            fields=(
                f("Chief Complaint", clin.chief_complaint),
                f("Presenting Symptoms", clin.presenting_symptoms),
                f("Symptom Duration", clin.symptom_duration),
                f("Symptom Onset", clin.symptom_onset),
                f("Examination Findings", clin.examination_findings),
                f("Clinical Observations", clin.clinical_observations),
                f(
                    "Preliminary Diagnosis (Clinician)",
                    clin.working_diagnosis,
                    override_text=draft.working_diagnosis,
                ),
            ),
        ),
        PDFSection(
            title="3. Vital Signs",
            fields=(
                f("Blood Pressure", vit.blood_pressure),
                f("Heart Rate", vit.heart_rate),
                f("Respiratory Rate", vit.respiratory_rate),
                f("Temperature", vit.temperature),
                f("Oxygen Saturation", vit.oxygen_saturation),
                f("Weight", vit.weight),
                f("Height", vit.height),
            ),
        ),
        PDFSection(
            title="4. Relevant Medical & Surgical History",
            fields=(
                f("Medical History", clin.relevant_medical_history),
                f("Surgical History", clin.relevant_surgical_history),
                f("Known Allergies", inv.known_allergies),
            ),
        ),
        PDFSection(
            title="5. Investigation Results & Current Treatment",
            fields=(
                f("Laboratory Results", inv.laboratory_results),
                f("Imaging Results", inv.imaging_results),
                f("Other Investigations", inv.other_investigations),
                f("Current Medications", inv.current_medications),
                f("Treatment Provided", inv.treatment_already_provided),
            ),
        ),
        PDFSection(
            title="6. Referral Details & Clinical Notes",
            fields=(
                f("Referring Clinician", det.referring_clinician),
                f("Reason for Referral", det.referral_reason),
                f("Requested Specialty", det.requested_specialty, override_text=str(specialty_name)),
                f("Requested Department", det.requested_department),
                f("Requested Service", det.requested_service),
                f("Required Procedures / Treatment", det.required_procedures),
                f("Required Equipment / Capabilities", det.required_equipment),
                f("Urgency Classification", det.urgency_level, override_text=urgency_label),
                f(
                    "Referring Hospital",
                    det.referring_hospital_id,
                    override_text=f"{ref_hosp.name} ({ref_hosp.code}), {ref_hosp.city}",
                ),
                f("Destination Hospital", det.destination_hospital_id, override_text=dest_text),
                f("Additional Clinical Notes", det.relevant_clinical_context),
            ),
        ),
    )

    return PDFReferralPacketSpec(
        reference_number=ref_code,
        document_title=document_title,
        generated_at_iso=generated_at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        document_version=document_version,
        draft_version=draft.draft_version,
        referring_hospital_name=ref_hosp.name,
        referring_hospital_code=ref_hosp.code,
        referring_hospital_city=ref_hosp.city,
        receiving_hospital_name=dest_hosp.name if dest_hosp else None,
        receiving_hospital_code=dest_hosp.code if dest_hosp else None,
        requested_specialty=str(specialty_name),
        urgency_level=urgency_label,
        clinician_name=generating_user.full_name,
        clinician_role_label="Referring Liaison",
        sections=sections,
    )


def _evaluate_outdated(
    doc: ReferralDocument,
    draft: ReferralDraft | None,
) -> tuple[bool, str | None]:
    if not doc.is_current:
        return True, "Superseded by a newer generated document version."
    if draft is not None:
        if doc.source_draft_version is not None and draft.draft_version > doc.source_draft_version:
            return (
                True,
                f"Referral draft updated to v{draft.draft_version} after document v{doc.version} was generated (draft v{doc.source_draft_version}).",
            )
    return False, None


def _serialize_document(
    doc: ReferralDocument,
    draft: ReferralDraft | None,
    referral: Referral | None,
) -> ReferralDocumentSummaryResponse:
    is_outdated, outdated_reason = _evaluate_outdated(doc, draft)
    ref_code = (
        referral.referral_code
        if referral is not None
        else (
            _compute_draft_reference(draft, None)
            if draft is not None
            else str(doc.structured_content.get("reference_number") or "REFERRAL-DOC")
        )
    )
    return ReferralDocumentSummaryResponse(
        id=doc.id,
        referral_id=doc.referral_id,
        draft_id=doc.draft_id,
        version=doc.version,
        source_draft_version=doc.source_draft_version,
        document_type=doc.document_type,
        title=doc.title,
        content_format=doc.content_format,
        checksum_sha256=doc.checksum_sha256,
        file_size_bytes=doc.file_size_bytes,
        generated_by_user_id=doc.generated_by_user_id,
        generated_by_name=doc.generated_by_user.full_name if doc.generated_by_user else None,
        is_current=doc.is_current,
        is_outdated=is_outdated,
        outdated_reason=outdated_reason,
        reference_number=ref_code,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


def _load_authorized_draft_for_referring(
    session: Session,
    *,
    user: User,
    draft_id: uuid.UUID,
) -> ReferralDraft:
    if user.role != UserRole.REFERRING_LIAISON:
        raise DocumentAccessDeniedError("Only Referring Liaisons may generate draft referral documents.")

    assignments = list_active_role_assignments(session, user=user, required_role=LiaisonRole.REFERRING)
    allowed_ids = {a.hospital_id for a in assignments}
    if not allowed_ids:
        raise DocumentAccessDeniedError("No active referring hospital assignment is configured.")

    draft = session.scalar(
        select(ReferralDraft)
        .options(
            selectinload(ReferralDraft.referring_hospital),
            selectinload(ReferralDraft.destination_hospital),
            selectinload(ReferralDraft.required_specialty),
            selectinload(ReferralDraft.referral).selectinload(Referral.current_receiving_hospital),
        )
        .where(ReferralDraft.id == draft_id)
    )
    if draft is None:
        raise DocumentNotFoundError("Referral draft not found.")
    if draft.created_by_user_id != user.id or draft.referring_hospital_id not in allowed_ids:
        raise DocumentAccessDeniedError(
            "Access denied: you are not authorized to access this referral draft's documents."
        )
    return draft


def generate_draft_document(
    session: Session,
    *,
    user: User,
    draft_id: uuid.UUID,
    title: str | None = None,
    settings: Settings | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> ReferralDocumentSummaryResponse:
    """Generate and persist a versioned institutional A4 PDF packet for an authorized draft."""
    cfg = settings or get_settings()
    draft = _load_authorized_draft_for_referring(session, user=user, draft_id=draft_id)

    if draft.extraction_status == DraftExtractionStatus.PENDING and not draft.extracted_data:
        raise DocumentValidationError(
            "Run referral information extraction before generating a PDF referral packet."
        )

    existing_docs = list(
        session.scalars(
            select(ReferralDocument)
            .where(ReferralDocument.draft_id == draft.id)
            .order_by(ReferralDocument.version.desc())
        ).all()
    )
    next_version = (existing_docs[0].version + 1) if existing_docs else 1
    for prev_doc in existing_docs:
        if prev_doc.is_current:
            prev_doc.is_current = False

    referral = draft.referral
    ref_code = _compute_draft_reference(draft, referral)
    doc_title = (title or "").strip() or f"Referral Packet {ref_code} (v{next_version})"
    now = datetime.now(timezone.utc)
    doc_id = uuid.uuid4()

    pdf_spec = _build_pdf_spec(
        draft=draft,
        referral=referral,
        document_version=next_version,
        document_title=doc_title,
        generated_at=now,
        generating_user=user,
    )
    pdf_bytes = render_referral_packet_pdf(pdf_spec)
    checksum = hashlib.sha256(pdf_bytes).hexdigest()

    rel_path = f"referral_documents/{draft.referring_hospital_id}/{doc_id}_v{next_version}.pdf"
    storage_root = cfg.resolved_storage_root
    target_path = _safe_resolve_under_root(storage_root, rel_path)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.with_suffix(".tmp")
    tmp_path.write_bytes(pdf_bytes)
    tmp_path.replace(target_path)

    structured_snapshot = {
        "reference_number": ref_code,
        "draft_version": draft.draft_version,
        "source_draft_updated_at": draft.updated_at.isoformat() if draft.updated_at else now.isoformat(),
        "referring_hospital_code": draft.referring_hospital.code,
        "receiving_hospital_code": (
            referral.current_receiving_hospital.code
            if referral and referral.current_receiving_hospital
            else (draft.destination_hospital.code if draft.destination_hospital else None)
        ),
        "requested_specialty": pdf_spec.requested_specialty,
        "urgency_level": pdf_spec.urgency_level,
    }

    document = ReferralDocument(
        id=doc_id,
        referral_id=referral.id if referral is not None else None,
        draft_id=draft.id,
        version=next_version,
        source_draft_version=draft.draft_version,
        document_type="CLINICAL_REFERRAL_PACKET",
        title=doc_title,
        content_format="PDF",
        structured_content=structured_snapshot,
        storage_relative_path=rel_path,
        checksum_sha256=checksum,
        file_size_bytes=len(pdf_bytes),
        generated_by_user_id=user.id,
        is_current=True,
    )
    session.add(document)
    session.flush()

    record_audit_log(
        session,
        actor_user_id=user.id,
        hospital_id=draft.referring_hospital_id,
        action="REFERRAL_DOCUMENT_GENERATED",
        resource_type="referral_document",
        resource_id=str(document.id),
        details={
            "draft_id": str(draft.id),
            "referral_id": str(referral.id) if referral is not None else None,
            "version": next_version,
            "source_draft_version": draft.draft_version,
            "sha256_prefix": checksum[:12],
            "file_size_bytes": len(pdf_bytes),
        },
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    session.refresh(document)
    document.generated_by_user = user
    return _serialize_document(document, draft, referral)


def list_draft_documents(
    session: Session,
    *,
    user: User,
    draft_id: uuid.UUID,
) -> ReferralDocumentListResponse:
    """List generated document versions and outdated status for an authorized draft."""
    draft = _load_authorized_draft_for_referring(session, user=user, draft_id=draft_id)
    docs = list(
        session.scalars(
            select(ReferralDocument)
            .options(selectinload(ReferralDocument.generated_by_user))
            .where(ReferralDocument.draft_id == draft.id)
            .order_by(ReferralDocument.version.desc())
        ).all()
    )
    items = [_serialize_document(doc, draft, draft.referral) for doc in docs]
    current_item = next((item for item in items if item.is_current), None)
    return ReferralDocumentListResponse(
        items=items,
        total=len(items),
        current_draft_version=draft.draft_version,
        has_current_document=current_item is not None,
        is_current_outdated=current_item.is_outdated if current_item is not None else False,
    )


def _assert_user_can_access_referral_documents(
    session: Session,
    *,
    user: User,
    referral: Referral,
) -> None:
    if user.role == UserRole.REFERRING_LIAISON:
        allowed_ids = {
            a.hospital_id
            for a in list_active_role_assignments(session, user=user, required_role=LiaisonRole.REFERRING)
        }
        if referral.referring_hospital_id not in allowed_ids:
            raise DocumentAccessDeniedError(
                "Access denied: referral does not belong to your active referring hospital."
            )
        return

    if user.role == UserRole.RECEIVING_LIAISON:
        allowed_ids = {
            a.hospital_id
            for a in list_active_role_assignments(session, user=user, required_role=LiaisonRole.RECEIVING)
        }
        attempt_hospitals = {
            attempt.receiving_hospital_id for attempt in referral.destination_attempts
        }
        if (
            referral.status == ReferralStatus.REFERRAL_DRAFT
            or (
                referral.current_receiving_hospital_id not in allowed_ids
                and not (attempt_hospitals & allowed_ids)
            )
        ):
            raise DocumentAccessDeniedError(
                "Access denied: referral has not been routed to your active receiving hospital."
            )
        return

    raise DocumentAccessDeniedError("Only authorized hospital liaisons may access clinical documents.")


def list_referral_documents(
    session: Session,
    *,
    user: User,
    referral_id: uuid.UUID,
) -> ReferralDocumentListResponse:
    """List documents associated with a submitted referral strictly within hospital scope."""
    referral = session.scalar(
        select(Referral)
        .options(
            selectinload(Referral.draft),
            selectinload(Referral.destination_attempts),
        )
        .where(Referral.id == referral_id)
    )
    if referral is None:
        raise DocumentNotFoundError("Referral not found.")
    _assert_user_can_access_referral_documents(session, user=user, referral=referral)

    docs = list(
        session.scalars(
            select(ReferralDocument)
            .options(selectinload(ReferralDocument.generated_by_user))
            .where(ReferralDocument.referral_id == referral.id)
            .order_by(ReferralDocument.version.desc())
        ).all()
    )
    items = [_serialize_document(doc, referral.draft, referral) for doc in docs]
    current_item = next((item for item in items if item.is_current), None)
    return ReferralDocumentListResponse(
        items=items,
        total=len(items),
        current_draft_version=referral.draft.draft_version if referral.draft else None,
        has_current_document=current_item is not None,
        is_current_outdated=current_item.is_outdated if current_item is not None else False,
    )


def load_authorized_document_download(
    session: Session,
    *,
    user: User,
    document_id: uuid.UUID,
    settings: Settings | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[bytes, str, uuid.UUID]:
    """Verify hospital-scoped permission, validate private storage path, and load PDF bytes."""
    cfg = settings or get_settings()
    document = session.scalar(
        select(ReferralDocument)
        .options(
            selectinload(ReferralDocument.draft),
            selectinload(ReferralDocument.referral).selectinload(Referral.destination_attempts),
        )
        .where(ReferralDocument.id == document_id)
    )
    if document is None:
        raise DocumentNotFoundError("Referral document not found.")

    audit_hospital_id: uuid.UUID
    if document.referral is not None:
        _assert_user_can_access_referral_documents(session, user=user, referral=document.referral)
        audit_hospital_id = document.referral.referring_hospital_id
        ref_code = document.referral.referral_code
    elif document.draft is not None:
        draft = _load_authorized_draft_for_referring(session, user=user, draft_id=document.draft.id)
        audit_hospital_id = draft.referring_hospital_id
        ref_code = _compute_draft_reference(draft, None)
    else:
        raise DocumentAccessDeniedError("Document has no valid parent scope.")

    if not document.storage_relative_path:
        raise DocumentNotFoundError("Document file path is missing.")

    target_path = _safe_resolve_under_root(cfg.resolved_storage_root, document.storage_relative_path)
    if not target_path.is_file():
        raise DocumentNotFoundError("Stored PDF artifact could not be located on disk.")

    pdf_bytes = target_path.read_bytes()
    actual_sha = hashlib.sha256(pdf_bytes).hexdigest()
    if document.checksum_sha256 and actual_sha != document.checksum_sha256:
        raise DocumentValidationError("Document integrity check failed (checksum mismatch).")

    safe_filename = f"referrix-referral-{ref_code}-v{document.version}.pdf"
    record_audit_log(
        session,
        actor_user_id=user.id,
        hospital_id=audit_hospital_id,
        action="REFERRAL_DOCUMENT_DOWNLOADED",
        resource_type="referral_document",
        resource_id=str(document.id),
        details={"version": document.version, "referral_id": str(document.referral_id) if document.referral_id else None},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    return pdf_bytes, safe_filename, audit_hospital_id
