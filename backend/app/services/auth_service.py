"""Authentication service handling credential verification, JWT issuance, and audit logs."""

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings, get_settings
from app.core.security import create_access_token, verify_password
from app.models.user import HospitalLiaisonAssignment, User
from app.services.audit_service import record_audit_log


class AuthenticationError(Exception):
    """Raised when email or password authentication fails."""


class AccountDisabledError(Exception):
    """Raised when a deactivated user attempts to sign in."""


def authenticate_user(
    session: Session,
    *,
    email: str,
    password: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
    settings: Settings | None = None,
) -> tuple[User, str, datetime, int]:
    """Authenticate a user by email/password and return user + signed access token."""
    cfg = settings or get_settings()
    normalized_email = email.strip().lower()

    user = session.scalar(
        select(User)
        .options(
            selectinload(User.primary_hospital),
            selectinload(User.liaison_assignments).selectinload(HospitalLiaisonAssignment.hospital),
            selectinload(User.liaison_assignments).selectinload(
                HospitalLiaisonAssignment.department
            ),
        )
        .where(func.lower(User.email) == normalized_email)
    )

    if user is None:
        record_audit_log(
            session,
            action="AUTH_LOGIN_FAILED",
            resource_type="auth",
            outcome="FAILED",
            details={"reason": "unknown_email", "email": normalized_email},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        session.commit()
        raise AuthenticationError("Invalid email or password.")

    if not verify_password(password, user.hashed_password):
        record_audit_log(
            session,
            actor_user_id=user.id,
            hospital_id=user.primary_hospital_id,
            action="AUTH_LOGIN_FAILED",
            resource_type="auth",
            resource_id=str(user.id),
            outcome="FAILED",
            details={"reason": "invalid_password"},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        session.commit()
        raise AuthenticationError("Invalid email or password.")

    if not user.is_active:
        record_audit_log(
            session,
            actor_user_id=user.id,
            hospital_id=user.primary_hospital_id,
            action="AUTH_LOGIN_DENIED",
            resource_type="auth",
            resource_id=str(user.id),
            outcome="DENIED",
            details={"reason": "account_disabled"},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        session.commit()
        raise AccountDisabledError("Account is deactivated. Contact a Super Admin.")

    user.last_login_at = datetime.now(timezone.utc)
    token, expires_at = create_access_token(
        subject=str(user.id),
        role=user.role.value,
        email=user.email,
        hospital_id=str(user.primary_hospital_id) if user.primary_hospital_id else None,
        settings=cfg,
    )
    record_audit_log(
        session,
        actor_user_id=user.id,
        hospital_id=user.primary_hospital_id,
        action="AUTH_LOGIN_SUCCESS",
        resource_type="auth",
        resource_id=str(user.id),
        outcome="SUCCESS",
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    session.refresh(user)

    expires_in = cfg.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    return user, token, expires_at, expires_in


def log_user_logout(
    session: Session,
    *,
    user: User,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> None:
    """Record an explicit logout audit trail event for the authenticated user."""
    record_audit_log(
        session,
        actor_user_id=user.id,
        hospital_id=user.primary_hospital_id,
        action="AUTH_LOGOUT",
        resource_type="auth",
        resource_id=str(user.id),
        outcome="SUCCESS",
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
