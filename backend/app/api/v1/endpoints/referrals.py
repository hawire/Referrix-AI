"""Authenticated hospital-scoped referral submission, receiving review, and rerouting endpoints."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import (
    extract_request_audit_context,
    require_any_liaison,
    require_receiving_liaison,
    require_referring_liaison,
)
from app.api.v1.endpoints._ai_errors import raise_ai_provider_http_error
from app.api.v1.endpoints.ai_conversations import get_optional_ai_provider
from app.core.config import get_settings
from app.db.session import get_db
from app.models.enums import ReferralStatus, UrgencyLevel
from app.models.hospital import Specialty
from app.models.user import User
from app.schemas.extraction import ReferralDraftDetailResponse
from app.schemas.manual_referral import (
    DocumentExtractionResultResponse,
    DocumentExtractionUploadRequest,
    ManualReferralDraftUpsertRequest,
)
from app.schemas.referral_workflow import (
    AlternativeMatchResponse,
    ReceivingDecisionRequest,
    ReferralCancelRequest,
    ReferralDetailResponse,
    ReferralListResponse,
    ReferralRerouteRequest,
    ReferralSubmitRequest,
    ReferringProvideInfoRequest,
)
from app.schemas.specialty import SpecialtySummary
from app.services.ai.base import AIProviderClient, AIProviderError
from app.services.manual_referral_service import (
    ManualReferralAccessDeniedError,
    ManualReferralConflictError,
    ManualReferralNotFoundError,
    ManualReferralValidationError,
    create_manual_referral_draft,
    extract_document_into_draft,
    update_manual_referral_draft,
)
from app.services.referral_workflow_service import (
    ReferralAccessDeniedError,
    ReferralConflictError,
    ReferralNotFoundError,
    ReferralValidationError,
    cancel_referral,
    get_alternative_hospital_candidates,
    get_referral_detail,
    list_scoped_referrals,
    mark_referral_under_review,
    provide_additional_info,
    record_receiving_decision,
    reroute_referral_to_alternative_hospital,
    submit_referral_from_draft,
)

router = APIRouter(prefix="/referrals", tags=["referrals"])


@router.post(
    "/submit",
    response_model=ReferralDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a confirmed referral draft to a selected receiving hospital",
)
def submit_referral_endpoint(
    payload: ReferralSubmitRequest,
    request: Request,
    current_user: User = Depends(require_referring_liaison),
    db: Session = Depends(get_db),
) -> ReferralDetailResponse:
    """Transactionally submit a referral draft, preventing duplicates and linking documents."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        return submit_referral_from_draft(
            db,
            user=current_user,
            payload=payload,
            settings=get_settings(),
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except ReferralNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ReferralAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ReferralConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ReferralValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.get(
    "",
    response_model=ReferralListResponse,
    summary="List hospital-scoped outgoing (referring) or incoming (receiving) referrals",
)
def list_referrals_endpoint(
    hospital_id: uuid.UUID | None = Query(default=None),
    status_filter: ReferralStatus | None = Query(default=None, alias="status"),
    urgency_level: UrgencyLevel | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_any_liaison),
    db: Session = Depends(get_db),
) -> ReferralListResponse:
    """List referrals strictly scoped to the caller's active referring or receiving hospital."""
    try:
        return list_scoped_referrals(
            db,
            user=current_user,
            hospital_id=hospital_id,
            status_filter=status_filter,
            urgency_level=urgency_level,
            search=search,
            limit=limit,
            offset=offset,
        )
    except ReferralAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.get(
    "/specialties",
    response_model=list[SpecialtySummary],
    summary="List active canonical specialties for manual and assisted referral creation",
)
def list_active_referral_specialties(
    _: User = Depends(require_any_liaison),
    db: Session = Depends(get_db),
) -> list[SpecialtySummary]:
    """Return active canonical medical specialties accessible to authenticated hospital liaisons."""
    rows = db.scalars(
        select(Specialty).where(Specialty.is_active.is_(True)).order_by(Specialty.name.asc())
    ).all()
    return [SpecialtySummary.model_validate(s) for s in rows]


@router.post(
    "/manual-drafts",
    response_model=ReferralDraftDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a manual referral draft completely independent of AI or chatbot",
)
def create_manual_referral_draft_endpoint(
    payload: ManualReferralDraftUpsertRequest,
    request: Request,
    current_user: User = Depends(require_referring_liaison),
    db: Session = Depends(get_db),
) -> ReferralDraftDetailResponse:
    """Create and persist a structured manual referral draft for the liaison's authorized hospital."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        return create_manual_referral_draft(
            db,
            user=current_user,
            payload=payload,
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except ManualReferralAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ManualReferralValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.patch(
    "/manual-drafts/{draft_id}",
    response_model=ReferralDraftDetailResponse,
    summary="Save updates to an unsubmitted manual or assisted referral draft without AI",
)
def update_manual_referral_draft_endpoint(
    draft_id: uuid.UUID,
    payload: ManualReferralDraftUpsertRequest,
    request: Request,
    current_user: User = Depends(require_referring_liaison),
    db: Session = Depends(get_db),
) -> ReferralDraftDetailResponse:
    """Persist liaison edits to a manual or assisted referral draft cleanly without calling AI."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        return update_manual_referral_draft(
            db,
            user=current_user,
            draft_id=draft_id,
            payload=payload,
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except ManualReferralNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ManualReferralAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ManualReferralConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ManualReferralValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.post(
    "/extract-document",
    response_model=DocumentExtractionResultResponse,
    summary="Optional AI extraction of an uploaded referral document into a reviewable draft",
)
def extract_uploaded_referral_document_endpoint(
    payload: DocumentExtractionUploadRequest,
    request: Request,
    current_user: User = Depends(require_referring_liaison),
    db: Session = Depends(get_db),
    ai_provider: AIProviderClient | None = Depends(get_optional_ai_provider),
) -> DocumentExtractionResultResponse:
    """Optionally extract structured fields, missing items, and hospital matches from an uploaded file."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        return extract_document_into_draft(
            db,
            user=current_user,
            payload=payload,
            settings=get_settings(),
            ai_provider=ai_provider,
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except ManualReferralNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ManualReferralAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ManualReferralConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ManualReferralValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    except AIProviderError as exc:
        raise_ai_provider_http_error(exc)


@router.get(
    "/{referral_id}",
    response_model=ReferralDetailResponse,
    summary="Retrieve full hospital-scoped referral details, attempts, documents, and coordination history",
)
def get_referral_detail_endpoint(
    referral_id: uuid.UUID,
    current_user: User = Depends(require_any_liaison),
    db: Session = Depends(get_db),
) -> ReferralDetailResponse:
    """Return full referral workflow details for authorized referring or receiving hospital liaisons."""
    try:
        return get_referral_detail(db, user=current_user, referral_id=referral_id)
    except ReferralNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ReferralAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.post(
    "/{referral_id}/mark-under-review",
    response_model=ReferralDetailResponse,
    summary="Mark an incoming submitted referral as under review by the receiving hospital",
)
def mark_under_review_endpoint(
    referral_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(require_receiving_liaison),
    db: Session = Depends(get_db),
) -> ReferralDetailResponse:
    """Transition SUBMITTED referral to RECEIVING_HOSPITAL_REVIEW."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        return mark_referral_under_review(
            db,
            user=current_user,
            referral_id=referral_id,
            settings=get_settings(),
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except ReferralNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ReferralAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ReferralConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post(
    "/{referral_id}/decision",
    response_model=ReferralDetailResponse,
    summary="Accept, reject (with required reason), or request additional information for an incoming referral",
)
def record_decision_endpoint(
    referral_id: uuid.UUID,
    payload: ReceivingDecisionRequest,
    request: Request,
    current_user: User = Depends(require_receiving_liaison),
    db: Session = Depends(get_db),
) -> ReferralDetailResponse:
    """Record receiving liaison decision strictly enforcing state transitions and reasons."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        return record_receiving_decision(
            db,
            user=current_user,
            referral_id=referral_id,
            payload=payload,
            settings=get_settings(),
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except ReferralNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ReferralAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ReferralConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ReferralValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.post(
    "/{referral_id}/provide-info",
    response_model=ReferralDetailResponse,
    summary="Submit requested additional information from the referring hospital",
)
def provide_info_endpoint(
    referral_id: uuid.UUID,
    payload: ReferringProvideInfoRequest,
    request: Request,
    current_user: User = Depends(require_referring_liaison),
    db: Session = Depends(get_db),
) -> ReferralDetailResponse:
    """Respond to ADDITIONAL_INFO_REQUESTED and return referral to receiving review."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        return provide_additional_info(
            db,
            user=current_user,
            referral_id=referral_id,
            payload=payload,
            settings=get_settings(),
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except ReferralNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ReferralAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ReferralConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get(
    "/{referral_id}/alternative-candidates",
    response_model=AlternativeMatchResponse,
    summary="Recommend alternative hospitals for a declined or resource-blocked referral",
)
def alternative_candidates_endpoint(
    referral_id: uuid.UUID,
    current_user: User = Depends(require_referring_liaison),
    db: Session = Depends(get_db),
) -> AlternativeMatchResponse:
    """Reuse Phase 9 verified resource matching excluding failed/prior destinations."""
    try:
        return get_alternative_hospital_candidates(db, user=current_user, referral_id=referral_id)
    except ReferralNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ReferralAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.post(
    "/{referral_id}/reroute",
    response_model=ReferralDetailResponse,
    summary="Confirm and route a referral to an alternative destination hospital",
)
def reroute_referral_endpoint(
    referral_id: uuid.UUID,
    payload: ReferralRerouteRequest,
    request: Request,
    current_user: User = Depends(require_referring_liaison),
    db: Session = Depends(get_db),
) -> ReferralDetailResponse:
    """Confirm human-selected alternative hospital and record a new destination attempt."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        return reroute_referral_to_alternative_hospital(
            db,
            user=current_user,
            referral_id=referral_id,
            payload=payload,
            settings=get_settings(),
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except ReferralNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ReferralAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ReferralConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ReferralValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.post(
    "/{referral_id}/cancel",
    response_model=ReferralDetailResponse,
    summary="Cancel an active outgoing referral",
)
def cancel_referral_endpoint(
    referral_id: uuid.UUID,
    payload: ReferralCancelRequest,
    request: Request,
    current_user: User = Depends(require_referring_liaison),
    db: Session = Depends(get_db),
) -> ReferralDetailResponse:
    """Withdraw a non-terminal referral by the owning Referring Liaison."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        return cancel_referral(
            db,
            user=current_user,
            referral_id=referral_id,
            payload=payload,
            settings=get_settings(),
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except ReferralNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ReferralAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ReferralConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
