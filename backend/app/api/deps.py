"""FastAPI authentication, RBAC, and hospital-scoped authorization dependencies."""

from collections.abc import Callable
import uuid

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security import (
    InvalidTokenError,
    JwtNotConfiguredError,
    TokenExpiredError,
    decode_access_token,
)
from app.db.session import get_db
from app.models.enums import UserRole
from app.models.hospital import Hospital
from app.models.user import User
from app.services.user_service import get_accessible_hospital_ids, load_user_with_relations

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Authenticate the caller via Bearer JWT and load their active User record."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = decode_access_token(credentials.credentials)
    except TokenExpiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has expired.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate authentication credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except JwtNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is not configured.",
        ) from exc

    try:
        user_id = uuid.UUID(str(payload["sub"]))
    except (ValueError, KeyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate authentication credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = load_user_with_relations(db, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate authentication credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated. Contact a Super Admin.",
        )

    return user


def require_roles(*allowed_roles: UserRole) -> Callable[[User], User]:
    """Build a FastAPI dependency enforcing that the caller holds an allowed role."""

    def _dependency(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to perform this action.",
            )
        return current_user

    return _dependency


require_super_admin = require_roles(UserRole.SUPER_ADMIN)
require_referring_liaison = require_roles(UserRole.REFERRING_LIAISON)
require_receiving_liaison = require_roles(UserRole.RECEIVING_LIAISON)
require_any_liaison = require_roles(UserRole.REFERRING_LIAISON, UserRole.RECEIVING_LIAISON)


def verify_hospital_access(
    hospital_id: uuid.UUID,
    current_user: User,
    db: Session,
) -> Hospital:
    """Enforce hospital-scoped access: Super Admins see all; liaisons only assigned hospitals."""
    if current_user.role != UserRole.SUPER_ADMIN:
        allowed_ids = get_accessible_hospital_ids(db, current_user)
        if hospital_id not in allowed_ids:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: you are not authorized for this hospital.",
            )

    hospital = db.get(Hospital, hospital_id)
    if hospital is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Hospital not found.",
        )
    return hospital


def extract_request_audit_context(request: Request) -> tuple[str | None, str | None]:
    """Return client IP address and User-Agent string for audit log enrichment."""
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    return client_ip, user_agent
