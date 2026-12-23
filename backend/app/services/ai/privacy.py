"""Conservative server-side PII detection and redaction for AI chat context and tools."""

import re

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")

_INTL_PHONE_RE = re.compile(
    r"(?<!\w)\+\d{1,3}[\s.\-]?\(?\d{1,4}\)?(?:[\s.\-]?\d{2,4}){2,4}\b"
)
_LOCAL_ZERO_PHONE_RE = re.compile(r"\b0[1-9]\d(?:[\s.\-]?\d){7,9}\b")
_GROUPED_PHONE_RE = re.compile(r"\b\d{3}[\s.\-]\d{3}[\s.\-]\d{4}\b")
_LABELED_PHONE_RE = re.compile(
    r"(?i)\b(?:phone|tel|telephone|mobile|cell|whatsapp|contact\s*(?:no\.?|number|#))"
    r"\s*[:=#\-]?\s*\+?\d[\d\s.\-()]{5,18}\d\b"
)

_DOB_LABELED_RE = re.compile(
    r"(?i)\b(?:dob|d\.o\.b\.?|date\s+of\s+birth|birth\s*date|birthdate|born(?:\s+on)?)"
    r"\s*[:=\-]?\s*(?:\d{4}[\/\-]\d{1,2}[\/\-]\d{1,2}|\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4}|[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{2,4})"
)
_BORN_YEAR_RE = re.compile(r"(?i)\bborn\s+in\s+(?:19\d{2}|20[0-2]\d)\b")
_SLASH_BIRTH_DATE_RE = re.compile(
    r"\b\d{1,2}[\/\-]\d{1,2}[\/\-](?:19\d{2}|20[01]\d)\b"
)

_ID_LABELED_RE = re.compile(
    r"(?i)\b(?:mrn|patient[\s_]*id|national[\s_]*id|fayda|fan|fin|kebele[\s_]*id"
    r"|passport(?:\s*no\.?|\s*number)?|ssn|tin|license[\s_]*no\.?"
    r"|medical[\s_]*record(?:\s*number)?|chart[\s_]*no\.?)"
    r"\s*[:=#\-]?\s*(?!(?:none|null|unknown|redacted|missing|n/a|na)\b)[A-Za-z0-9_\-]{3,32}"
)
_LONG_NUMERIC_ID_RE = re.compile(
    r"(?<![A-Za-z0-9\-])\b(?:\d{10,18}|\d{4}[\s\-]\d{4}[\s\-]\d{4}(?:[\s\-]\d{4})?)\b(?![\-A-Za-z0-9])"
)

_PATIENT_NAME_LABELED_RE = re.compile(
    r"(?i)\b(?:patient(?:\s+full)?\s+name|patient['’]?s\s+name|full\s+name"
    r"|contact\s+name|next\s+of\s+kin|guardian(?:\s+name)?|relative(?:\s+name)?)"
    r"\s*[:=\-]\s*(?!(?:unknown|redacted|missing|anonymous|synthetic|none|n/a|na)\b)"
    r"[A-Za-z][A-Za-z'\-]+(?:\s+[A-Za-z][A-Za-z'\-]+){0,3}"
)
_PATIENT_COLON_NAME_RE = re.compile(
    r"(?i)\bpatient\s*[:=\-]\s*(?!(?:unknown|redacted|missing|anonymous|synthetic|male|female|adult|child)\b)"
    r"[A-Za-z][A-Za-z'\-]+(?:\s+[A-Za-z][A-Za-z'\-]+){0,3}"
)
_PATIENT_TITLECASE_PAIR_RE = re.compile(
    r"\b[Pp]atient\s+(?!(?:Case|Transfer|Notes|Summary|Referral|Draft|Monitoring|Evaluation|Information)\b)"
    r"[A-Z][a-z'\-]{1,24}\s+[A-Z][a-z'\-]{1,24}\b"
)
_HONORIFIC_NAME_RE = re.compile(
    r"\b(?:Mr|Mrs|Ms|Miss)\.?\s+[A-Z][a-z'\-]{1,24}(?:\s+[A-Z][a-z'\-]{1,24}){0,2}\b"
)

_ADDRESS_LABELED_RE = re.compile(
    r"(?i)\b(?:home\s+|patient\s+|residential\s+)?address\s*[:=\-]\s*[^\n;]{3,120}"
)
_PO_BOX_RE = re.compile(r"(?i)\bP\.?\s*O\.?\s*Box\s+[A-Za-z0-9\-]+")
_SUBCITY_OR_WOREDA_RE = re.compile(
    r"(?i)\b(?:sub[\s\-]?city|woreda|wereda|kebele)\s*[:=\-#]?\s*[A-Za-z0-9\-]{1,24}\b"
)
_STREET_ADDRESS_RE = re.compile(
    r"\b\d{1,5}\s+[A-Za-z0-9.'\-]+\s+(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr)\.?\b"
)


def detect_suspected_identifying_categories(text: str | None) -> list[str]:
    """Return human-readable categories of suspected direct identifiers in text (no raw values)."""
    if not text or not text.strip():
        return []
    normalized = " ".join(text.split())
    categories: list[str] = []

    if _EMAIL_RE.search(normalized):
        categories.append("email address")

    if (
        _INTL_PHONE_RE.search(normalized)
        or _LOCAL_ZERO_PHONE_RE.search(normalized)
        or _GROUPED_PHONE_RE.search(normalized)
        or _LABELED_PHONE_RE.search(normalized)
    ):
        categories.append("phone number")

    if _ID_LABELED_RE.search(normalized) or _LONG_NUMERIC_ID_RE.search(normalized):
        categories.append("identification number")

    if (
        _DOB_LABELED_RE.search(normalized)
        or _BORN_YEAR_RE.search(normalized)
        or _SLASH_BIRTH_DATE_RE.search(normalized)
    ):
        categories.append("date of birth")

    if (
        _PATIENT_NAME_LABELED_RE.search(normalized)
        or _PATIENT_COLON_NAME_RE.search(normalized)
        or _PATIENT_TITLECASE_PAIR_RE.search(normalized)
        or _HONORIFIC_NAME_RE.search(normalized)
    ):
        categories.append("patient name")

    if (
        _ADDRESS_LABELED_RE.search(normalized)
        or _PO_BOX_RE.search(normalized)
        or _SUBCITY_OR_WOREDA_RE.search(normalized)
        or _STREET_ADDRESS_RE.search(normalized)
    ):
        categories.append("address")

    return categories


def redact_identifying_free_text(
    value: str | None,
    max_len: int | None = 240,
) -> str | None:
    """Scrub emails, phones, DOBs, IDs, patient names, and addresses from free text."""
    if value is None:
        return None
    cleaned = " ".join(value.split())
    cleaned = _EMAIL_RE.sub("[REDACTED_EMAIL]", cleaned)
    cleaned = _INTL_PHONE_RE.sub("[REDACTED_PHONE]", cleaned)
    cleaned = _LOCAL_ZERO_PHONE_RE.sub("[REDACTED_PHONE]", cleaned)
    cleaned = _GROUPED_PHONE_RE.sub("[REDACTED_PHONE]", cleaned)
    cleaned = _LABELED_PHONE_RE.sub("[REDACTED_PHONE]", cleaned)
    cleaned = _DOB_LABELED_RE.sub("[REDACTED_DOB]", cleaned)
    cleaned = _BORN_YEAR_RE.sub("[REDACTED_DOB]", cleaned)
    cleaned = _SLASH_BIRTH_DATE_RE.sub("[REDACTED_DOB]", cleaned)
    cleaned = _ID_LABELED_RE.sub("[REDACTED_ID]", cleaned)
    cleaned = _LONG_NUMERIC_ID_RE.sub("[REDACTED_ID]", cleaned)
    cleaned = _PATIENT_NAME_LABELED_RE.sub("[REDACTED_NAME]", cleaned)
    cleaned = _PATIENT_COLON_NAME_RE.sub("[REDACTED_NAME]", cleaned)
    cleaned = _PATIENT_TITLECASE_PAIR_RE.sub("[REDACTED_NAME]", cleaned)
    cleaned = _HONORIFIC_NAME_RE.sub("[REDACTED_NAME]", cleaned)
    cleaned = _ADDRESS_LABELED_RE.sub("[REDACTED_ADDRESS]", cleaned)
    cleaned = _PO_BOX_RE.sub("[REDACTED_ADDRESS]", cleaned)
    cleaned = _SUBCITY_OR_WOREDA_RE.sub("[REDACTED_ADDRESS]", cleaned)
    cleaned = _STREET_ADDRESS_RE.sub("[REDACTED_ADDRESS]", cleaned)
    if max_len is None or len(cleaned) <= max_len:
        return cleaned
    return f"{cleaned[: max(1, max_len - 3)].rstrip()}..."
