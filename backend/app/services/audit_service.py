"""Audit logging service for security, authentication, and administrative actions."""

from typing import Any
import uuid

from sqlalchemy.orm import Session

from app.models.governance import AuditLog


def record_audit_log(
    session: Session,
    *,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    actor_user_id: uuid.UUID | None = None,
    hospital_id: uuid.UUID | None = None,
    outcome: str = "SUCCESS",
    details: dict[str, Any] | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> AuditLog:
    """Append an audit log entry to the active SQLAlchemy session."""
    entry = AuditLog(
        actor_user_id=actor_user_id,
        hospital_id=hospital_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        outcome=outcome,
        details=details,
        ip_address=ip_address,
        user_agent=user_agent[:255] if user_agent else None,
    )
    session.add(entry)
    return entry
