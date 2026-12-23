"""Deterministic, explainable Phase 9 hospital resource matching service."""

from datetime import datetime, timezone
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.conversation import ReferralDraft
from app.models.enums import (
    LiaisonRole,
    ResourceAvailabilityStatus,
    ResourceType,
    UrgencyLevel,
    UserRole,
)
from app.models.hospital import Hospital, HospitalDepartment, HospitalResource, Specialty
from app.models.user import User
from app.schemas.auth import HospitalSummary
from app.schemas.extraction import FieldCertainty, FieldVerificationStatus, StructuredReferralData
from app.schemas.matching import (
    HospitalMatchCandidate,
    HospitalMatchRequest,
    HospitalMatchResponse,
    HospitalResourceResponse,
    MatchingFactorBreakdown,
)
from app.services.audit_service import record_audit_log
from app.services.hospital_resource_service import serialize_hospital_resource
from app.services.hospital_scope_service import (
    LIAISON_USER_ROLES,
    LiaisonScopeForbiddenError,
    resolve_authorized_hospital_scope,
)

SCORING_METHODOLOGY: dict[str, int] = {
    "specialty_and_department": 40,
    "verified_resource_availability": 35,
    "facility_capability_and_urgency": 15,
    "geographic_suitability": 10,
}


class MatchingValidationError(Exception):
    """Raised when matching request parameters or selected destination fail validation."""


class MatchingAccessDeniedError(Exception):
    """Raised when the caller lacks hospital-scoped permission for matching or draft update."""


class MatchingNotFoundError(Exception):
    """Raised when a draft, specialty, or hospital cannot be found."""


def _resolve_match_criteria(
    session: Session,
    *,
    user: User,
    payload: HospitalMatchRequest,
) -> tuple[
    Hospital | None,
    Specialty | None,
    str | None,
    UrgencyLevel | None,
    list[ResourceType],
    set[uuid.UUID],
]:
    draft: ReferralDraft | None = None
    if payload.draft_id is not None:
        draft = session.scalar(
            select(ReferralDraft)
            .options(
                selectinload(ReferralDraft.referring_hospital),
                selectinload(ReferralDraft.required_specialty),
            )
            .where(ReferralDraft.id == payload.draft_id)
        )
        if draft is None:
            raise MatchingNotFoundError("Referral draft not found.")
        if user.role in LIAISON_USER_ROLES:
            try:
                resolve_authorized_hospital_scope(
                    session,
                    user=user,
                    required_role=LiaisonRole.REFERRING,
                    requested_hospital_id=draft.referring_hospital_id,
                )
            except LiaisonScopeForbiddenError as exc:
                raise MatchingAccessDeniedError(str(exc)) from exc
            if draft.created_by_user_id != user.id:
                raise MatchingAccessDeniedError("Access denied: draft ownership mismatch.")

    referring_hospital: Hospital | None = draft.referring_hospital if draft else None
    if referring_hospital is None and payload.referring_hospital_id is not None:
        referring_hospital = session.get(Hospital, payload.referring_hospital_id)
        if referring_hospital is None:
            raise MatchingNotFoundError("Referring hospital not found.")

    if referring_hospital is None and user.role in LIAISON_USER_ROLES:
        try:
            referring_hospital, _ = resolve_authorized_hospital_scope(
                session,
                user=user,
                required_role=LiaisonRole.REFERRING,
                requested_hospital_id=None,
            )
        except LiaisonScopeForbiddenError:
            referring_hospital = None

    specialty: Specialty | None = None
    spec_id = payload.required_specialty_id or (draft.required_specialty_id if draft else None)
    if spec_id is not None:
        specialty = session.get(Specialty, spec_id)
    elif payload.required_specialty_name:
        cleaned = payload.required_specialty_name.strip().lower()
        specialty = session.scalar(
            select(Specialty).where(
                Specialty.is_active.is_(True),
                (func.lower(Specialty.name) == cleaned) | (func.lower(Specialty.code) == cleaned),
            )
        )
    elif draft is not None and draft.required_specialty is not None:
        specialty = draft.required_specialty

    spec_name = (
        specialty.name
        if specialty is not None
        else (payload.required_specialty_name.strip() if payload.required_specialty_name else None)
    )
    urgency = payload.urgency_level or (draft.urgency_level if draft else None)

    req_resources = list(payload.required_resource_types)
    if not req_resources and urgency in {UrgencyLevel.CRITICAL, UrgencyLevel.EMERGENCY}:
        req_resources.append(ResourceType.ICU_BED)

    requested_capabilities: list[str] = []
    if draft is not None and isinstance(draft.required_resources, list):
        for item in draft.required_resources:
            cleaned_cap = str(item).strip()
            if cleaned_cap and cleaned_cap not in requested_capabilities:
                requested_capabilities.append(cleaned_cap)

    excluded = set(payload.exclude_hospital_ids)
    if referring_hospital is not None:
        excluded.add(referring_hospital.id)

    return referring_hospital, specialty, spec_name, urgency, req_resources, excluded, requested_capabilities


def match_hospitals_for_referral(
    session: Session,
    *,
    user: User,
    payload: HospitalMatchRequest,
) -> HospitalMatchResponse:
    """Evaluate active hospitals using verified department, specialty, resource, and location data."""
    now = datetime.now(timezone.utc)
    (
        referring_hospital,
        required_specialty,
        required_spec_name,
        urgency,
        required_resource_types,
        excluded_ids,
        requested_capabilities,
    ) = _resolve_match_criteria(session, user=user, payload=payload)

    hospitals = list(
        session.scalars(
            select(Hospital)
            .options(
                selectinload(Hospital.departments).selectinload(HospitalDepartment.specialty),
                selectinload(Hospital.resources).selectinload(HospitalResource.department),
                selectinload(Hospital.resources).selectinload(HospitalResource.specialty),
                selectinload(Hospital.resources).selectinload(HospitalResource.verified_by_user),
            )
            .where(Hospital.is_active.is_(True))
            .order_by(Hospital.name.asc())
        ).all()
    )

    preferred_city = (
        (payload.preferred_city or (referring_hospital.city if referring_hospital else "")).strip().lower()
    )
    preferred_region = (
        (payload.preferred_region or (referring_hospital.region if referring_hospital else "")).strip().lower()
    )

    candidates: list[HospitalMatchCandidate] = []
    evaluated_count = 0

    for hospital in hospitals:
        if hospital.id in excluded_ids:
            continue
        evaluated_count += 1

        active_depts = [d for d in hospital.departments if d.is_active]
        active_resources = [r for r in hospital.resources if r.is_active]

        match_reasons: list[str] = []
        warnings: list[str] = []
        missing_info: list[str] = []

        # 1. Required Specialty & Active Department Match (40 pts max)
        spec_score = 0.0
        matching_specs: list[str] = []
        matching_depts: list[str] = []
        for dept in active_depts:
            dept_spec = dept.specialty
            if required_specialty is not None and dept.specialty_id == required_specialty.id and dept_spec and dept_spec.is_active:
                spec_score = 40.0
                if dept_spec.name not in matching_specs:
                    matching_specs.append(dept_spec.name)
                matching_depts.append(dept.name)
            elif required_spec_name and dept_spec and required_spec_name.lower() in dept_spec.name.lower():
                spec_score = max(spec_score, 32.0)
                if dept_spec.name not in matching_specs:
                    matching_specs.append(dept_spec.name)
                matching_depts.append(dept.name)
            elif required_specialty is not None and dept_spec and required_specialty.category and dept_spec.category == required_specialty.category:
                spec_score = max(spec_score, 20.0)
                if dept_spec.name not in matching_specs:
                    matching_specs.append(dept_spec.name)
                matching_depts.append(dept.name)

        if required_specialty is None and not required_spec_name:
            if active_depts:
                spec_score = 20.0
                matching_depts = [d.name for d in active_depts[:4]]
                matching_specs = sorted({d.specialty.name for d in active_depts if d.specialty is not None})[:4]
                match_reasons.append(f"Active hospital with {len(active_depts)} registered clinical department(s).")
            else:
                missing_info.append("No active clinical departments are registered.")
        elif spec_score >= 32.0:
            match_reasons.append(
                f"Active department(s) {', '.join(matching_depts)} match requested specialty '{required_spec_name}'."
            )
        elif spec_score > 0:
            warnings.append(
                f"Only related-category specialty departments found ({', '.join(matching_specs)}); confirm specialist availability."
            )
        else:
            warnings.append(
                f"No active department registered for specialty '{required_spec_name}'."
            )

        # 2. Verified Resource Availability & Capacity (35 pts max)
        serialized_resources: list[HospitalResourceResponse] = [
            serialize_hospital_resource(r, now=now) for r in active_resources
        ]
        verified_available: list[HospitalResourceResponse] = []
        verified_limited: list[HospitalResourceResponse] = []
        verified_unavailable: list[HospitalResourceResponse] = []
        unknown_or_unverified: list[HospitalResourceResponse] = []

        for sr in serialized_resources:
            if not sr.is_verified or sr.is_stale or sr.availability_status == ResourceAvailabilityStatus.UNKNOWN:
                unknown_or_unverified.append(sr)
            elif sr.availability_status == ResourceAvailabilityStatus.AVAILABLE:
                verified_available.append(sr)
            elif sr.availability_status == ResourceAvailabilityStatus.LIMITED:
                verified_limited.append(sr)
            else:
                verified_unavailable.append(sr)

        last_updated = max(
            (r.verified_at or r.updated_at for r in serialized_resources),
            default=None,
        )

        # Filter resources relevant to requested specialty or requested resource types when scoring
        relevant_available = [
            r
            for r in verified_available
            if (required_specialty is not None and r.specialty_id == required_specialty.id)
            or (r.resource_type in required_resource_types)
            or (not required_specialty and not required_resource_types)
        ] or verified_available

        resource_score = 0.0
        if not serialized_resources:
            missing_info.append("Hospital has no registered resource capacity records.")
            warnings.append("Capacity is unverified (no resource inventory records).")
        elif relevant_available and any(
            r.available_capacity is None or r.available_capacity > 0 for r in relevant_available
        ):
            # Weight verified available capacity explicitly without inventing numbers
            has_type_match = bool(
                [r for r in relevant_available if r.resource_type in required_resource_types]
                or (required_specialty and [r for r in relevant_available if r.specialty_id == required_specialty.id])
            )
            resource_score = 35.0 if has_type_match or not (required_specialty or required_resource_types) else 25.0
            match_reasons.append(
                f"{len(relevant_available)} verified available resource(s) recorded."
            )
        elif verified_limited:
            resource_score = 18.0
            warnings.append("Relevant resources are verified as LIMITED capacity.")
        elif verified_unavailable and not unknown_or_unverified:
            resource_score = 0.0
            warnings.append("Registered relevant resources are currently UNAVAILABLE or under maintenance.")
        else:
            resource_score = 0.0
            warnings.append("Resource availability is UNKNOWN, UNVERIFIED, or STALE (>72h); do not assume bed/service availability.")

        # 3. Facility Capability & Urgency Alignment (15 pts max)
        capability_score = 0.0
        lvl = (hospital.facility_level or "").lower()
        if "comprehensive specialized" in lvl:
            capability_score += 8.0
            match_reasons.append(f"Facility level: {hospital.facility_level}.")
        elif "specialized" in lvl:
            capability_score += 6.0
        elif hospital.facility_level:
            capability_score += 4.0
        else:
            missing_info.append("Facility level is unspecified.")

        if urgency in {UrgencyLevel.CRITICAL, UrgencyLevel.EMERGENCY}:
            critical_ok = any(
                r.resource_type in {ResourceType.ICU_BED, ResourceType.NICU_BED, ResourceType.OPERATING_THEATER}
                and r.is_verified
                and not r.is_stale
                and r.availability_status in {ResourceAvailabilityStatus.AVAILABLE, ResourceAvailabilityStatus.LIMITED}
                for r in serialized_resources
            )
            if critical_ok:
                capability_score += 7.0
                match_reasons.append("Verified acute/critical care unit available for urgent/critical triage.")
            else:
                warnings.append("High-urgency referral: verified ICU/critical-care capacity is unavailable or unverified.")
        else:
            capability_score += 7.0

        # 4. Geographic Suitability (10 pts max)
        geo_score = 0.0
        if hospital.city and preferred_city and hospital.city.strip().lower() == preferred_city:
            geo_score = 10.0
            match_reasons.append(f"Located in same city ({hospital.city}).")
        elif hospital.region and preferred_region and hospital.region.strip().lower() == preferred_region:
            geo_score = 6.0
            match_reasons.append(f"Located in same region ({hospital.region}).")
        elif hospital.city:
            geo_score = 2.0
        else:
            missing_info.append("Hospital city/region location data incomplete.")

        total_score = round(spec_score + resource_score + capability_score + geo_score, 2)

        # Tier assignment strictly enforces honesty about unknown/unverified capacity
        if spec_score == 0.0 and (required_specialty is not None or required_spec_name):
            tier = "UNSUITABLE"
        elif verified_unavailable and not verified_available and not verified_limited and not unknown_or_unverified:
            tier = "UNSUITABLE"
        elif resource_score >= 25.0:
            tier = "RECOMMENDED_VERIFIED"
        elif resource_score > 0.0:
            tier = "LIMITED_CAPACITY"
        else:
            tier = "UNVERIFIED_CAPACITY"

        if tier == "UNSUITABLE" and not payload.include_unsuitable:
            continue

        for req_cap in requested_capabilities:
            req_lower = req_cap.lower()
            matched_verified = [
                r
                for r in verified_available + verified_limited
                if req_lower in r.name.lower() or (r.code and req_lower in r.code.lower())
            ]
            matched_unverified = [
                r
                for r in unknown_or_unverified
                if req_lower in r.name.lower() or (r.code and req_lower in r.code.lower())
            ]
            if matched_verified:
                match_reasons.append(
                    f"Verified capability/equipment registered: {matched_verified[0].name} ({req_cap})."
                )
            elif matched_unverified:
                missing_info.append(
                    f"Requested capability '{req_cap}' is unverified/stale ({matched_unverified[0].name}); confirm availability with receiving hospital."
                )
            else:
                missing_info.append(
                    f"Confirm availability with receiving hospital for requested capability/equipment: '{req_cap}'."
                )

        candidates.append(
            HospitalMatchCandidate(
                hospital=HospitalSummary.model_validate(hospital),
                availability_tier=tier,  # type: ignore[arg-type]
                match_score=total_score,
                factor_breakdown=MatchingFactorBreakdown(
                    specialty_department_score=spec_score,
                    verified_resource_score=resource_score,
                    capability_urgency_score=capability_score,
                    geographic_suitability_score=geo_score,
                    total_score=total_score,
                ),
                matching_specialties=matching_specs,
                matching_departments=matching_depts,
                verified_resources=verified_available + verified_limited + verified_unavailable,
                unknown_or_unverified_resources=unknown_or_unverified,
                last_resource_updated_at=last_updated,
                match_reasons=match_reasons,
                warnings=warnings,
                missing_information=missing_info,
            )
        )

    tier_priority = {
        "RECOMMENDED_VERIFIED": 0,
        "LIMITED_CAPACITY": 1,
        "UNVERIFIED_CAPACITY": 2,
        "UNSUITABLE": 3,
    }
    candidates.sort(
        key=lambda c: (tier_priority[c.availability_tier], -c.match_score, c.hospital.name)
    )

    return HospitalMatchResponse(
        scoring_methodology=SCORING_METHODOLOGY,
        required_specialty_name=required_spec_name,
        urgency_level=urgency,
        referring_hospital=HospitalSummary.model_validate(referring_hospital) if referring_hospital else None,
        candidates=candidates,
        total_evaluated=evaluated_count,
    )


def select_draft_destination(
    session: Session,
    *,
    user: User,
    draft_id: uuid.UUID,
    destination_hospital_id: uuid.UUID,
    selection_notes: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> HospitalSummary:
    """Persist liaison-confirmed destination hospital selection on an owned referral draft."""
    if user.role not in LIAISON_USER_ROLES:
        raise MatchingAccessDeniedError("Only authorized hospital liaisons may select a destination hospital.")

    draft = session.scalar(
        select(ReferralDraft).where(ReferralDraft.id == draft_id)
    )
    if draft is None:
        raise MatchingNotFoundError("Referral draft not found.")

    try:
        resolve_authorized_hospital_scope(
            session,
            user=user,
            required_role=LiaisonRole.REFERRING,
            requested_hospital_id=draft.referring_hospital_id,
        )
    except LiaisonScopeForbiddenError as exc:
        raise MatchingAccessDeniedError(str(exc)) from exc

    if draft.created_by_user_id != user.id:
        raise MatchingAccessDeniedError("Access denied: draft ownership mismatch.")
    if destination_hospital_id == draft.referring_hospital_id:
        raise MatchingValidationError("Destination hospital cannot be the same as the referring hospital.")

    target = session.get(Hospital, destination_hospital_id)
    if target is None or not target.is_active:
        raise MatchingValidationError("Selected destination hospital does not exist or is inactive.")

    structured = StructuredReferralData.model_validate(draft.extracted_data or {})
    dest_node = structured.referral_details.destination_hospital_id
    dest_node.value = str(target.id)
    dest_node.certainty = FieldCertainty.HIGH
    dest_node.verification_status = FieldVerificationStatus.HUMAN_VERIFIED
    dest_node.source_quote = "Liaison destination selection"
    dest_node.conflicting_values = []
    dest_node.conflict_note = None

    draft.destination_hospital_id = target.id
    draft.extracted_data = structured.model_dump(mode="json")
    draft.draft_version = (draft.draft_version or 1) + 1

    record_audit_log(
        session,
        actor_user_id=user.id,
        hospital_id=draft.referring_hospital_id,
        action="REFERRAL_DRAFT_DESTINATION_SELECTED",
        resource_type="referral_draft",
        resource_id=str(draft.id),
        details={
            "destination_hospital_id": str(target.id),
            "destination_hospital_code": target.code,
            "has_notes": bool(selection_notes),
        },
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    return HospitalSummary.model_validate(target)
