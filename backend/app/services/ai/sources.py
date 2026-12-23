"""Safe, non-PHI structured source attribution extracted strictly from approved DB tool results."""

from typing import Any

from app.schemas.ai import (
    AIRetrievalMetadataResponse,
    AIRetrievalStatusType,
    AISourceCategory,
    AISourceItemResponse,
    AIToolStatusNoticeResponse,
    VerificationFreshnessStatus,
)
from app.services.ai.base import sanitize_untrusted_text
from app.services.ai.tools import ExecutedToolRecord

MAX_PERSISTED_SOURCES = 25

_TOOL_META: dict[str, tuple[AISourceCategory, str]] = {
    "get_dashboard_summary": ("dashboard_summary", "Hospital dashboard summary"),
    "search_referrals": ("referral", "Referral search"),
    "get_referral_details": ("referral", "Referral record details"),
    "get_my_referral_drafts": ("draft", "My referral drafts"),
    "search_hospital_network": ("hospital", "Hospital network directory"),
    "get_hospital_resources": ("hospital_resource", "Hospital resource availability"),
    "get_my_notifications": ("notification", "My notifications"),
}

_VALID_VERIFICATION_STATES: set[str] = {
    "VERIFIED",
    "STALE",
    "UNVERIFIED",
    "DEMO_ONLY",
    "UNKNOWN",
}


def _safe_str(value: Any, *, max_len: int = 160) -> str | None:
    if value is None:
        return None
    text = sanitize_untrusted_text(" ".join(str(value).split()))
    if not text:
        return None
    return text[:max_len]


def _normalize_verification_status(item: dict[str, Any]) -> VerificationFreshnessStatus:
    """Strictly derive verification freshness without ever reporting stale/demo data as VERIFIED."""
    is_demo = bool(item.get("is_demo_data"))
    is_stale = bool(item.get("is_stale"))
    is_verified = bool(item.get("is_verified"))
    raw = str(
        item.get("effective_verification_state") or item.get("verification_status") or ""
    ).strip().upper()

    if is_demo or raw == "DEMO_ONLY":
        return "DEMO_ONLY"
    if is_stale or raw == "STALE":
        return "STALE"
    if raw == "VERIFIED":
        return "VERIFIED" if is_verified else "UNVERIFIED"
    if raw in _VALID_VERIFICATION_STATES:
        return raw  # type: ignore[return-value]
    return "UNKNOWN"


def _compact_metadata(raw: dict[str, str | int | float | bool | None]) -> dict[str, str | int | float | bool | None]:
    return {k: v for k, v in raw.items() if v is not None and v != ""}


def _extract_dashboard_sources(tool_name: str, data: dict[str, Any]) -> list[AISourceItemResponse]:
    hospital = data.get("hospital") if isinstance(data.get("hospital"), dict) else {}
    hosp_id = _safe_str(hospital.get("id"), max_len=64)
    hosp_code = _safe_str(hospital.get("code"), max_len=32)
    hosp_name = _safe_str(hospital.get("name"), max_len=140)
    scope = _safe_str(data.get("scope"), max_len=32) or "both"

    meta: dict[str, str | int | float | bool | None] = {"scope": scope}
    ref_sum = data.get("referring_summary")
    if isinstance(ref_sum, dict) and isinstance(ref_sum.get("stats"), dict):
        stats = ref_sum["stats"]
        meta["referring_total"] = stats.get("total_referrals")
        meta["referring_pending"] = stats.get("pending_referrals")
        meta["referring_accepted"] = stats.get("accepted_referrals")
    recv_sum = data.get("receiving_summary")
    if isinstance(recv_sum, dict) and isinstance(recv_sum.get("stats"), dict):
        stats = recv_sum["stats"]
        meta["receiving_total"] = stats.get("total_incoming_referrals")
        meta["receiving_pending"] = stats.get("pending_incoming_referrals")
        meta["receiving_accepted"] = stats.get("accepted_referrals")

    title = f"Dashboard Summary — {hosp_code}" if hosp_code else "Hospital Dashboard Summary"
    key = hosp_id or hosp_code or "dashboard"
    return [
        AISourceItemResponse(
            source_id=f"dashboard_summary:{key}",
            category="dashboard_summary",
            tool_name=tool_name,
            title=title,
            record_id=hosp_id,
            record_code=hosp_code,
            hospital_code=hosp_code,
            hospital_name=hosp_name,
            retrieved=True,
            metadata=_compact_metadata(meta),
        )
    ]


def _extract_referral_search_sources(
    tool_name: str, data: dict[str, Any]
) -> list[AISourceItemResponse]:
    raw_items = data.get("items")
    if not isinstance(raw_items, list):
        return []
    out: list[AISourceItemResponse] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        ref_id = _safe_str(item.get("id"), max_len=64)
        ref_code = _safe_str(item.get("referral_code"), max_len=40)
        ref_hosp = _safe_str(item.get("referring_hospital_code"), max_len=32)
        recv_hosp = _safe_str(item.get("receiving_hospital_code"), max_len=32)
        hosp_code = ref_hosp or _safe_str(data.get("hospital_code"), max_len=32)
        hosp_name = _safe_str(item.get("referring_hospital_name"), max_len=140)
        status = _safe_str(item.get("status"), max_len=40)
        urgency = _safe_str(item.get("urgency_level"), max_len=32)

        title = f"Referral {ref_code}" if ref_code else "Referral Record"
        if status:
            title = f"{title} ({status})"

        key = ref_id or ref_code or f"idx_{len(out)}"
        out.append(
            AISourceItemResponse(
                source_id=f"referral:{key}",
                category="referral",
                tool_name=tool_name,
                title=title,
                record_id=ref_id,
                record_code=ref_code,
                hospital_code=hosp_code,
                hospital_name=hosp_name,
                retrieved=True,
                metadata=_compact_metadata(
                    {
                        "direction": _safe_str(item.get("direction"), max_len=24),
                        "status": status,
                        "urgency_level": urgency,
                        "required_specialty": _safe_str(
                            item.get("required_specialty_name"), max_len=100
                        ),
                        "referring_hospital": ref_hosp,
                        "receiving_hospital": recv_hosp,
                        "submitted_at": _safe_str(item.get("submitted_at"), max_len=40),
                        "updated_at": _safe_str(item.get("updated_at"), max_len=40),
                    }
                ),
            )
        )
    return out


def _extract_referral_detail_sources(
    tool_name: str, data: dict[str, Any]
) -> list[AISourceItemResponse]:
    ref_id = _safe_str(data.get("id"), max_len=64)
    ref_code = _safe_str(data.get("referral_code"), max_len=40)
    if not ref_id and not ref_code:
        return []
    ref_hosp = data.get("referring_hospital") if isinstance(data.get("referring_hospital"), dict) else {}
    recv_hosp = (
        data.get("current_receiving_hospital")
        if isinstance(data.get("current_receiving_hospital"), dict)
        else {}
    )
    status = _safe_str(data.get("status"), max_len=40)
    title = f"Referral {ref_code}" if ref_code else "Referral Detail"
    if status:
        title = f"{title} ({status})"

    key = ref_id or ref_code or "detail"
    return [
        AISourceItemResponse(
            source_id=f"referral:{key}",
            category="referral",
            tool_name=tool_name,
            title=title,
            record_id=ref_id,
            record_code=ref_code,
            hospital_code=_safe_str(ref_hosp.get("code"), max_len=32),
            hospital_name=_safe_str(ref_hosp.get("name"), max_len=140),
            retrieved=True,
            metadata=_compact_metadata(
                {
                    "direction": _safe_str(data.get("direction_for_caller"), max_len=24),
                    "status": status,
                    "urgency_level": _safe_str(data.get("urgency_level"), max_len=32),
                    "required_specialty": _safe_str(
                        data.get("required_specialty_name"), max_len=100
                    ),
                    "referring_hospital": _safe_str(ref_hosp.get("code"), max_len=32),
                    "receiving_hospital": _safe_str(recv_hosp.get("code"), max_len=32),
                    "attempts_count": len(data.get("destination_attempts") or []),
                    "responses_count": len(data.get("responses") or []),
                    "appointments_count": len(data.get("appointments") or []),
                    "transfers_count": len(data.get("transfers") or []),
                    "submitted_at": _safe_str(data.get("submitted_at"), max_len=40),
                    "updated_at": _safe_str(data.get("updated_at"), max_len=40),
                }
            ),
        )
    ]


def _extract_draft_sources(tool_name: str, data: dict[str, Any]) -> list[AISourceItemResponse]:
    drafts: list[dict[str, Any]] = []
    if data.get("mode") == "single_draft" and isinstance(data.get("draft"), dict):
        drafts = [data["draft"]]
    elif isinstance(data.get("items"), list):
        drafts = [d for d in data["items"] if isinstance(d, dict)]

    out: list[AISourceItemResponse] = []
    for d in drafts:
        draft_id = _safe_str(d.get("id"), max_len=64)
        spec = _safe_str(d.get("required_specialty_name"), max_len=100)
        hosp_code = _safe_str(d.get("referring_hospital_code"), max_len=32)
        hosp_name = _safe_str(d.get("referring_hospital_name"), max_len=140)
        ext_status = _safe_str(d.get("extraction_status"), max_len=40)
        title = f"Referral Draft — {spec}" if spec else "My Referral Draft"

        missing_count = d.get("missing_fields_count")
        if missing_count is None and isinstance(d.get("missing_fields"), list):
            missing_count = len(d["missing_fields"])

        conflict_count = d.get("conflicting_fields_count")
        if conflict_count is None and isinstance(d.get("conflicting_fields"), list):
            conflict_count = len(d["conflicting_fields"])

        key = draft_id or f"draft_{len(out)}"
        out.append(
            AISourceItemResponse(
                source_id=f"draft:{key}",
                category="draft",
                tool_name=tool_name,
                title=title,
                record_id=draft_id,
                record_code=None,
                hospital_code=hosp_code,
                hospital_name=hosp_name,
                retrieved=True,
                metadata=_compact_metadata(
                    {
                        "referring_hospital": hosp_code,
                        "required_specialty": spec,
                        "urgency_level": _safe_str(d.get("urgency_level"), max_len=32),
                        "extraction_status": ext_status,
                        "is_validated": bool(d.get("is_validated"))
                        if d.get("is_validated") is not None
                        else None,
                        "missing_fields_count": missing_count
                        if isinstance(missing_count, int)
                        else None,
                        "conflicting_fields_count": conflict_count
                        if isinstance(conflict_count, int)
                        else None,
                        "updated_at": _safe_str(d.get("updated_at"), max_len=40),
                    }
                ),
            )
        )
    return out


def _extract_hospital_network_sources(
    tool_name: str, data: dict[str, Any]
) -> list[AISourceItemResponse]:
    raw_hospitals = data.get("hospitals")
    if not isinstance(raw_hospitals, list):
        return []
    out: list[AISourceItemResponse] = []
    for hosp in raw_hospitals:
        if not isinstance(hosp, dict):
            continue
        hosp_id = _safe_str(hosp.get("id"), max_len=64)
        hosp_code = _safe_str(hosp.get("code"), max_len=32)
        hosp_name = _safe_str(hosp.get("name"), max_len=140)
        depts = hosp.get("departments") if isinstance(hosp.get("departments"), list) else []
        specialties = sorted(
            {
                s
                for d in depts
                if isinstance(d, dict)
                for s in [_safe_str(d.get("specialty_name"), max_len=64)]
                if s
            }
        )[:8]

        if hosp_name and hosp_code:
            title = f"{hosp_name} ({hosp_code})"
        else:
            title = hosp_name or hosp_code or "Network Hospital"

        key = hosp_id or hosp_code or f"hosp_{len(out)}"
        out.append(
            AISourceItemResponse(
                source_id=f"hospital:{key}",
                category="hospital",
                tool_name=tool_name,
                title=title,
                record_id=hosp_id,
                record_code=hosp_code,
                hospital_code=hosp_code,
                hospital_name=hosp_name,
                retrieved=True,
                metadata=_compact_metadata(
                    {
                        "city": _safe_str(hosp.get("city"), max_len=64),
                        "region": _safe_str(hosp.get("region"), max_len=64),
                        "facility_level": _safe_str(hosp.get("facility_level"), max_len=64),
                        "assigned_to_user": bool(hosp.get("is_assigned_to_user"))
                        if hosp.get("is_assigned_to_user") is not None
                        else None,
                        "department_count": len(depts),
                        "specialties": ", ".join(specialties) if specialties else None,
                    }
                ),
            )
        )
    return out


def _extract_hospital_resource_sources(
    tool_name: str, data: dict[str, Any]
) -> list[AISourceItemResponse]:
    raw_items = data.get("items")
    if not isinstance(raw_items, list):
        return []
    out: list[AISourceItemResponse] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        res_id = _safe_str(item.get("id"), max_len=64)
        res_code = _safe_str(item.get("code"), max_len=40)
        res_name = _safe_str(item.get("name"), max_len=120) or "Hospital Resource"
        hosp_code = _safe_str(item.get("hospital_code"), max_len=32)
        hosp_name = _safe_str(item.get("hospital_name"), max_len=140)
        ver_status = _normalize_verification_status(item)
        freshness_note = _safe_str(item.get("verification_advisory"), max_len=200)

        avail_cap = item.get("available_capacity")
        total_cap = item.get("total_capacity")
        unit = _safe_str(item.get("unit"), max_len=32) or ""
        capacity_str: str | None = None
        if avail_cap is not None and total_cap is not None:
            capacity_str = f"{avail_cap}/{total_cap} {unit}".strip()
        elif total_cap is not None:
            capacity_str = f"{total_cap} {unit}".strip()

        title = f"{res_name} — {hosp_code}" if hosp_code else res_name
        key = res_id or f"{hosp_code or 'h'}_{res_code or res_name}_{len(out)}"
        out.append(
            AISourceItemResponse(
                source_id=f"hospital_resource:{key}",
                category="hospital_resource",
                tool_name=tool_name,
                title=title,
                record_id=res_id,
                record_code=res_code,
                hospital_code=hosp_code,
                hospital_name=hosp_name,
                verification_status=ver_status,
                freshness_note=freshness_note,
                retrieved=True,
                metadata=_compact_metadata(
                    {
                        "resource_type": _safe_str(item.get("resource_type"), max_len=40),
                        "availability_status": _safe_str(item.get("availability_status"), max_len=32),
                        "capacity": capacity_str,
                        "department": _safe_str(item.get("department_name"), max_len=80),
                        "specialty": _safe_str(item.get("specialty_name"), max_len=80),
                        "verified_at": _safe_str(item.get("verified_at"), max_len=40),
                        "updated_at": _safe_str(item.get("updated_at"), max_len=40),
                    }
                ),
            )
        )
    return out


def _extract_notification_sources(
    tool_name: str, data: dict[str, Any]
) -> list[AISourceItemResponse]:
    raw_items = data.get("items")
    if not isinstance(raw_items, list):
        return []
    out: list[AISourceItemResponse] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        notif_id = _safe_str(item.get("id"), max_len=64)
        hosp_code = _safe_str(item.get("hospital_code"), max_len=32)
        notif_type = _safe_str(item.get("notification_type"), max_len=64) or "SYSTEM_NOTIFICATION"
        title = (
            f"Notification ({hosp_code}): {notif_type}"
            if hosp_code
            else f"Notification: {notif_type}"
        )

        key = notif_id or f"notif_{len(out)}"
        out.append(
            AISourceItemResponse(
                source_id=f"notification:{key}",
                category="notification",
                tool_name=tool_name,
                title=title,
                record_id=notif_id,
                record_code=None,
                hospital_code=hosp_code,
                hospital_name=None,
                retrieved=True,
                metadata=_compact_metadata(
                    {
                        "notification_type": notif_type,
                        "hospital_code": hosp_code,
                        "referral_id": _safe_str(item.get("referral_id"), max_len=64),
                        "is_read": bool(item.get("is_read"))
                        if item.get("is_read") is not None
                        else None,
                        "created_at": _safe_str(item.get("created_at"), max_len=40),
                    }
                ),
            )
        )
    return out


_TOOL_EXTRACTORS = {
    "get_dashboard_summary": _extract_dashboard_sources,
    "search_referrals": _extract_referral_search_sources,
    "get_referral_details": _extract_referral_detail_sources,
    "get_my_referral_drafts": _extract_draft_sources,
    "search_hospital_network": _extract_hospital_network_sources,
    "get_hospital_resources": _extract_hospital_resource_sources,
    "get_my_notifications": _extract_notification_sources,
}


def build_assistant_source_attribution(
    executed_tools: tuple[ExecutedToolRecord, ...] | list[ExecutedToolRecord],
) -> tuple[list[AISourceItemResponse], AIRetrievalMetadataResponse]:
    """Derive non-PHI, deduplicated source items and retrieval outcome metadata from tool runs.

    Only successfully executed tools contribute source entries. Failed tools are never
    promoted as successful sources and are explicitly separated from empty search results.
    """
    if not executed_tools:
        return [], AIRetrievalMetadataResponse(retrieval_status="not_used")

    deduped_by_id: dict[str, AISourceItemResponse] = {}
    ordered_ids: list[str] = []
    succeeded_count = 0
    failed_tools: list[AIToolStatusNoticeResponse] = []
    empty_tools: list[AIToolStatusNoticeResponse] = []

    for record in executed_tools:
        category, label = _TOOL_META.get(record.tool_name, ("dashboard_summary", record.tool_name))
        if record.status != "ok" or not isinstance(record.result_data, dict):
            msg = (
                "Duplicate lookup skipped; confirm earlier retrieval results."
                if record.error_code == "DUPLICATE_TOOL_CALL"
                else "Database retrieval failed; requested records could not be confirmed."
            )
            failed_tools.append(
                AIToolStatusNoticeResponse(
                    tool_name=record.tool_name,
                    category=category,
                    label=label,
                    message=msg,
                )
            )
            continue

        succeeded_count += 1
        extractor = _TOOL_EXTRACTORS.get(record.tool_name)
        extracted = extractor(record.tool_name, record.result_data) if extractor else []
        if not extracted:
            empty_tools.append(
                AIToolStatusNoticeResponse(
                    tool_name=record.tool_name,
                    category=category,
                    label=label,
                    message="No matching authorized records found.",
                )
            )
            continue

        for src in extracted:
            existing = deduped_by_id.get(src.source_id)
            if existing is None:
                deduped_by_id[src.source_id] = src
                ordered_ids.append(src.source_id)
            else:
                merged_meta = {**existing.metadata, **src.metadata}
                deduped_by_id[src.source_id] = src.model_copy(
                    update={
                        "metadata": merged_meta,
                        "hospital_code": src.hospital_code or existing.hospital_code,
                        "hospital_name": src.hospital_name or existing.hospital_name,
                        "record_code": src.record_code or existing.record_code,
                        "verification_status": src.verification_status
                        or existing.verification_status,
                        "freshness_note": src.freshness_note or existing.freshness_note,
                    }
                )

    all_sources = [deduped_by_id[sid] for sid in ordered_ids]
    capped_sources = all_sources[:MAX_PERSISTED_SOURCES]
    has_unverified = any(
        src.category == "hospital_resource"
        and src.verification_status in {"STALE", "UNVERIFIED", "DEMO_ONLY", "UNKNOWN"}
        for src in capped_sources
    )

    failed_count = len(failed_tools)
    empty_count = len(empty_tools)

    retrieval_status: AIRetrievalStatusType
    if succeeded_count == 0 and failed_count > 0:
        retrieval_status = "failed"
    elif succeeded_count > 0 and failed_count > 0:
        retrieval_status = "partial_failure"
    elif len(capped_sources) > 0:
        retrieval_status = "succeeded"
    else:
        retrieval_status = "empty"

    metadata = AIRetrievalMetadataResponse(
        retrieval_status=retrieval_status,
        total_sources=len(all_sources),
        truncated_sources=len(all_sources) > MAX_PERSISTED_SOURCES,
        has_unverified_or_stale_resources=has_unverified,
        succeeded_tool_count=succeeded_count,
        failed_tool_count=failed_count,
        empty_tool_count=empty_count,
        failed_tools=failed_tools,
        empty_tools=empty_tools,
    )
    return capped_sources, metadata
