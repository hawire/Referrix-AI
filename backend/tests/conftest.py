"""Pytest configuration and isolated PostgreSQL test database fixtures."""

from collections.abc import Generator
import os
from pathlib import Path

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.models import Base

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _resolve_test_database_url() -> str:
    """Resolve an isolated PostgreSQL test database URL, refusing dev DB names."""
    settings = get_settings()
    if settings.TEST_DATABASE_URL and settings.TEST_DATABASE_URL.strip():
        candidate = settings.TEST_DATABASE_URL.strip()
    elif settings.DATABASE_URL and settings.DATABASE_URL.strip():
        parsed = make_url(settings.DATABASE_URL.strip())
        db_name = parsed.database or "referrix_ai"
        test_db_name = db_name if db_name.endswith("_test") else f"{db_name}_test"
        candidate = parsed.set(database=test_db_name).render_as_string(hide_password=False)
    else:
        raise RuntimeError(
            "TEST_DATABASE_URL or DATABASE_URL must be configured before running DB tests."
        )

    parsed_candidate = make_url(candidate)
    if not parsed_candidate.database or "test" not in parsed_candidate.database.lower():
        raise RuntimeError(
            f"Refusing to run destructive test setup against non-test database: {parsed_candidate.database}"
        )
    return candidate


def _ensure_test_database_exists(test_url: str) -> None:
    """Create the isolated test database if it does not already exist."""
    parsed = make_url(test_url)
    target_db = parsed.database
    assert target_db is not None
    admin_url = parsed.set(database="postgres").render_as_string(hide_password=False)

    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT", connect_args={"connect_timeout": 5})
    try:
        with admin_engine.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :db_name"),
                {"db_name": target_db},
            ).scalar()
            if not exists:
                safe_ident = target_db.replace('"', '""')
                conn.execute(text(f'CREATE DATABASE "{safe_ident}"'))
    finally:
        admin_engine.dispose()


@pytest.fixture(scope="session")
def test_database_url() -> str:
    """Provide and migrate the isolated PostgreSQL test database once per session."""
    url = _resolve_test_database_url()
    _ensure_test_database_exists(url)

    previous_override = os.environ.get("ALEMBIC_DATABASE_URL")
    os.environ["ALEMBIC_DATABASE_URL"] = url
    try:
        alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
        command.upgrade(alembic_cfg, "head")
    finally:
        if previous_override is None:
            os.environ.pop("ALEMBIC_DATABASE_URL", None)
        else:
            os.environ["ALEMBIC_DATABASE_URL"] = previous_override

    return url


@pytest.fixture(scope="session")
def test_engine(test_database_url: str) -> Generator[Engine, None, None]:
    """Provide a SQLAlchemy Engine bound strictly to the isolated test database."""
    engine = create_engine(test_database_url, pool_pre_ping=True, connect_args={"connect_timeout": 5})
    try:
        yield engine
    finally:
        engine.dispose()


def _truncate_all_tables(engine: Engine) -> None:
    """Clear all rows across migrated tables in the test database."""
    table_names = [f'"{table.name}"' for table in reversed(Base.metadata.sorted_tables)]
    if not table_names:
        return
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE TABLE {', '.join(table_names)} RESTART IDENTITY CASCADE"))


@pytest.fixture()
def db_session(test_engine: Engine) -> Generator[Session, None, None]:
    """Provide a clean PostgreSQL Session per test with isolated table state."""
    _truncate_all_tables(test_engine)
    session_local = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
    session = session_local()
    try:
        yield session
    finally:
        session.rollback()
        session.close()
        _truncate_all_tables(test_engine)
