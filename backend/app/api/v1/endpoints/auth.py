"""Authentication endpoints: login, logout, active session profile, and guarded bootstrap."""

import hmac

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.security import JwtNotConfiguredError
from app.core.security_middleware import bootstrap_rate_limiter, login_rate_limiter
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import (
    LoginRequest,
    LogoutResponse,
    SuperAdminBootstrapRequest,
    SuperAdminBootstrapResponse,
    TokenResponse,
    UserProfileResponse,
)
from app.services.audit_service import record_audit_log
from app.services.auth_service import (
    AccountDisabledError,
    AuthenticationError,
    authenticate_user,
    log_user_logout,
)
from app.services.user_service import (
    DuplicateSuperAdminError,
    UserAlreadyExistsError,
    create_initial_super_admin,
)

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post("/login", response_model=TokenResponse, summary="Authenticate with email and password")
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Verify user credentials and issue a signed JWT access token."""
    settings = get_settings()
    client_ip = request.client.host if request.client else "unknown"
    bucket_key = f"login:{client_ip}:{payload.email.strip().lower()}"
    allowed, retry_after = login_rate_limiter.check_and_record(
        bucket_key,
        max_attempts=settings.AUTH_RATE_LIMIT_MAX_ATTEMPTS,
        window_seconds=settings.AUTH_RATE_LIMIT_WINDOW_SECONDS,
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many authentication attempts. Wait briefly and retry.",
            headers={"Retry-After": str(retry_after)},
        )

    user_agent = request.headers.get("user-agent")

    try:
        user, token, expires_at, expires_in = authenticate_user(
            db,
            email=payload.email,
            password=payload.password,
            ip_address=client_ip if client_ip != "unknown" else None,
            user_agent=user_agent,
        )
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except AccountDisabledError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except JwtNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is not configured.",
        ) from exc

    login_rate_limiter.reset(bucket_key)
    return TokenResponse(
        access_token=token,
        expires_in=expires_in,
        expires_at=expires_at,
        user=UserProfileResponse.model_validate(user),
    )


@router.post("/logout", response_model=LogoutResponse, summary="Audit session logout")
def logout(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LogoutResponse:
    """Record user logout; clients must immediately discard their Bearer JWT."""
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    log_user_logout(db, user=current_user, ip_address=client_ip, user_agent=user_agent)
    return LogoutResponse(message="Logged out successfully.")


@router.get("/me", response_model=UserProfileResponse, summary="Get authenticated user profile")
def read_auth_me(current_user: User = Depends(get_current_user)) -> UserProfileResponse:
    """Return the authenticated caller's profile and hospital assignments."""
    return UserProfileResponse.model_validate(current_user)


@router.post(
    "/bootstrap-super-admin",
    response_model=SuperAdminBootstrapResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Temporary one-time Super Admin bootstrap guarded by a high-entropy token",
)
def bootstrap_super_admin(
    payload: SuperAdminBootstrapRequest,
    request: Request,
    x_bootstrap_token: str | None = Header(default=None, alias="X-Bootstrap-Token"),
    db: Session = Depends(get_db),
) -> SuperAdminBootstrapResponse:
    """Initialize the very first Super Admin account when explicitly enabled and authorized."""
    settings = get_settings()
    expected_token = settings.effective_super_admin_bootstrap_token
    if expected_token is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Not found.",
        )

    client_ip = request.client.host if request.client else "unknown"
    bucket_key = f"bootstrap:{client_ip}"
    allowed, retry_after = bootstrap_rate_limiter.check_and_record(
        bucket_key,
        max_attempts=settings.BOOTSTRAP_RATE_LIMIT_MAX_ATTEMPTS,
        window_seconds=settings.BOOTSTRAP_RATE_LIMIT_WINDOW_SECONDS,
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many bootstrap attempts. Wait briefly and retry.",
            headers={"Retry-After": str(retry_after)},
        )

    user_agent = request.headers.get("user-agent")
    ip_addr = client_ip if client_ip != "unknown" else None

    provided_token = (x_bootstrap_token or "").strip()
    if not provided_token or not hmac.compare_digest(
        provided_token.encode("utf-8"),
        expected_token.encode("utf-8"),
    ):
        record_audit_log(
            db,
            action="SUPER_ADMIN_BOOTSTRAP_DENIED",
            resource_type="auth",
            outcome="DENIED",
            details={"reason": "invalid_or_missing_token"},
            ip_address=ip_addr,
            user_agent=user_agent,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing bootstrap authorization.",
        )

    try:
        admin = create_initial_super_admin(
            db,
            email=str(payload.email),
            full_name=payload.full_name,
            password=payload.password.get_secret_value(),
            ip_address=ip_addr,
            user_agent=user_agent,
        )
        db.commit()
    except (DuplicateSuperAdminError, UserAlreadyExistsError, IntegrityError) as exc:
        db.rollback()
        record_audit_log(
            db,
            action="SUPER_ADMIN_BOOTSTRAP_DENIED",
            resource_type="auth",
            outcome="DENIED",
            details={"reason": "already_initialized_or_conflict"},
            ip_address=ip_addr,
            user_agent=user_agent,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Super Admin initialization is not allowed because an account already exists.",
        ) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    db.refresh(admin)
    return SuperAdminBootstrapResponse.model_validate(admin)
