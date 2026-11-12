"""Secure CLI command to initialize the first Super Admin account.

Usage:
    python -m app.core.init_super_admin

Credentials can be provided via environment variables:
    SUPER_ADMIN_EMAIL
    SUPER_ADMIN_FULL_NAME
    SUPER_ADMIN_PASSWORD

If not set in environment variables and stdin is interactive, prompts securely
using getpass without echoing the password. Never creates default credentials
and never prints passwords or tokens.
"""

from getpass import getpass
import os
import sys

from sqlalchemy import select

from app.db.session import get_session_factory, transaction_scope
from app.models.enums import UserRole
from app.models.user import User
from app.services.user_service import (
    DuplicateSuperAdminError,
    UserAlreadyExistsError,
    create_initial_super_admin,
)


def _resolve_credentials() -> tuple[str, str, str]:
    """Read Super Admin credentials from environment variables or interactive prompts."""
    env_email = os.environ.get("SUPER_ADMIN_EMAIL", "").strip()
    env_name = os.environ.get("SUPER_ADMIN_FULL_NAME", "").strip()
    env_password = os.environ.get("SUPER_ADMIN_PASSWORD", "")

    if env_email and env_name and env_password:
        return env_email, env_name, env_password

    if not sys.stdin.isatty():
        raise RuntimeError(
            "Non-interactive shell detected and SUPER_ADMIN_EMAIL / "
            "SUPER_ADMIN_FULL_NAME / SUPER_ADMIN_PASSWORD are not all set."
        )

    email = env_email or input("Super Admin email: ").strip()
    full_name = env_name or input("Super Admin full name: ").strip()
    if env_password:
        password = env_password
    else:
        password = getpass("Super Admin password (min 10 characters, hidden): ")
        confirm = getpass("Confirm password (hidden): ")
        if password != confirm:
            raise ValueError("Passwords do not match.")

    return email, full_name, password


def run_cli() -> int:
    """Initialize the initial Super Admin safely without exposing secrets."""
    session_factory = get_session_factory()

    with session_factory() as session:
        existing_admin = session.scalar(select(User).where(User.role == UserRole.SUPER_ADMIN))
        if existing_admin is not None:
            print(
                f"Super Admin already exists ({existing_admin.email}). "
                "Duplicate initialization aborted."
            )
            return 1

    try:
        email, full_name, password = _resolve_credentials()
    except (RuntimeError, ValueError) as exc:
        print(f"Initialization error: {exc}", file=sys.stderr)
        return 1

    with session_factory() as session:
        try:
            with transaction_scope(session):
                admin = create_initial_super_admin(
                    session,
                    email=email,
                    full_name=full_name,
                    password=password,
                )
        except (DuplicateSuperAdminError, UserAlreadyExistsError, ValueError) as exc:
            print(f"Initialization failed: {exc}", file=sys.stderr)
            return 1

    print(f"Super Admin initialized successfully: id={admin.id}, email={admin.email}")
    return 0


if __name__ == "__main__":
    sys.exit(run_cli())
