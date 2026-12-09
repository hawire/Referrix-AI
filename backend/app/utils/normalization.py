"""Shared input normalization and validation helpers."""

import re

ENTITY_CODE_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9_-]*$")


def normalize_optional_text(value: str | None) -> str | None:
    """Strip whitespace from optional text values, converting blank strings to None."""
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def normalize_entity_code(value: str, *, field_label: str = "Code") -> str:
    """Normalize and validate an uppercase alphanumeric/hyphen/underscore identifier code."""
    cleaned = value.strip().upper()
    if len(cleaned) < 2 or len(cleaned) > 64:
        raise ValueError(f"{field_label} must be between 2 and 64 characters.")
    if not ENTITY_CODE_PATTERN.match(cleaned):
        raise ValueError(
            f"{field_label} must start with a letter or digit and contain only A-Z, 0-9, '-' or '_'."
        )
    return cleaned


def validate_required_text(value: str, *, min_length: int = 2) -> str:
    """Ensure a required text field meets the minimum trimmed length."""
    cleaned = value.strip()
    if len(cleaned) < min_length:
        raise ValueError(
            f"Field must contain at least {min_length} non-whitespace characters."
        )
    return cleaned
