"""Password hashing (Argon2id) and JWT access token utilities."""

from datetime import datetime, timedelta, timezone
from typing import Any
import uuid

import jwt
from jwt.exceptions import ExpiredSignatureError, InvalidTokenError as PyJWTInvalidTokenError
from pwdlib import PasswordHash
from pwdlib.exceptions import PwdlibError
from pwdlib.hashers.argon2 import Argon2Hasher

from app.core.config import (
    ALLOWED_JWT_ALGORITHMS,
    DEV_SECRET_MARKERS,
    PLACEHOLDER_SECRET_MARKERS,
    Settings,
    get_settings,
)

_password_hash = PasswordHash((Argon2Hasher(),))


class TokenError(Exception):
    """Base error raised for JWT token creation or verification failures."""


class TokenExpiredError(TokenError):
    """Raised when an access token has expired."""


class InvalidTokenError(TokenError):
    """Raised when a JWT token is malformed, tampered with, or has wrong claims."""


class JwtNotConfiguredError(RuntimeError):
    """Raised when JWT_SECRET_KEY is missing or weaker than 32 characters."""


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    if not plain_password:
        raise ValueError("Password cannot be empty.")
    return _password_hash.hash(plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a stored Argon2id hash."""
    if not plain_password or not hashed_password:
        return False
    try:
        return _password_hash.verify(plain_password, hashed_password)
    except PwdlibError:
        return False


def validate_jwt_configuration(settings: Settings | None = None) -> tuple[str, Settings]:
    """Validate JWT algorithm and secret strength (enforcing strict rules in production)."""
    cfg = settings or get_settings()
    if cfg.JWT_ALGORITHM not in ALLOWED_JWT_ALGORITHMS:
        raise JwtNotConfiguredError(f"Unsupported JWT algorithm: {cfg.JWT_ALGORITHM}")

    if not cfg.JWT_SECRET_KEY or len(cfg.JWT_SECRET_KEY.strip()) < 32:
        raise JwtNotConfiguredError(
            "JWT_SECRET_KEY must be configured with at least 32 characters."
        )

    secret = cfg.JWT_SECRET_KEY.strip()
    lowered = secret.lower()
    if any(marker in lowered for marker in PLACEHOLDER_SECRET_MARKERS):
        raise JwtNotConfiguredError(
            "JWT_SECRET_KEY cannot use a placeholder value."
        )

    if cfg.is_production:
        if any(marker in lowered for marker in DEV_SECRET_MARKERS):
            raise JwtNotConfiguredError(
                "JWT_SECRET_KEY cannot use a local development secret in production."
            )
        if len(set(secret)) < 10:
            raise JwtNotConfiguredError(
                "JWT_SECRET_KEY has insufficient character entropy for production."
            )

    return secret, cfg


def _require_jwt_secret(settings: Settings | None = None) -> tuple[str, Settings]:
    """Validate and return configured JWT secret and settings."""
    return validate_jwt_configuration(settings)


def create_access_token(
    *,
    subject: str,
    role: str,
    email: str,
    hospital_id: str | None = None,
    expires_delta: timedelta | None = None,
    settings: Settings | None = None,
) -> tuple[str, datetime]:
    """Generate a signed JWT access token and its UTC expiration timestamp."""
    secret, cfg = _require_jwt_secret(settings)
    now = datetime.now(timezone.utc)
    delta = expires_delta or timedelta(minutes=cfg.ACCESS_TOKEN_EXPIRE_MINUTES)
    expires_at = now + delta

    payload: dict[str, Any] = {
        "sub": subject,
        "email": email,
        "role": role,
        "hospital_id": hospital_id,
        "jti": str(uuid.uuid4()),
        "type": "access",
        "iat": now,
        "exp": expires_at,
    }
    token = jwt.encode(payload, secret, algorithm=cfg.JWT_ALGORITHM)
    return token, expires_at


def decode_access_token(token: str, settings: Settings | None = None) -> dict[str, Any]:
    """Decode and validate a JWT access token, enforcing signature and expiration."""
    secret, cfg = _require_jwt_secret(settings)
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            secret,
            algorithms=[cfg.JWT_ALGORITHM],
            options={"require": ["sub", "exp", "iat", "type", "role"]},
        )
    except ExpiredSignatureError as exc:
        raise TokenExpiredError("Access token has expired.") from exc
    except PyJWTInvalidTokenError as exc:
        raise InvalidTokenError("Invalid authentication token.") from exc

    if payload.get("type") != "access" or not payload.get("sub"):
        raise InvalidTokenError("Invalid authentication token type or subject.")
    return payload
