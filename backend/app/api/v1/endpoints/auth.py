"""Authentication endpoints: login, logout, and active session profile."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.security import JwtNotConfiguredError
from app.core.security_middleware import login_rate_limiter
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import LoginRequest, LogoutResponse, TokenResponse, UserProfileResponse
from app.services.auth_service import (
    AccountDisabledError,
    AuthenticationError,
    authenticate_user,
    log_user_logout,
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
