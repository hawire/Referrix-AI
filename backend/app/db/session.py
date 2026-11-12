"""Database engine lifecycle, session factory, and FastAPI dependencies."""

from collections.abc import Generator
from contextlib import contextmanager
import threading

from fastapi import HTTPException, status
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings


class DatabaseNotConfiguredError(RuntimeError):
    """Raised when a database operation is requested without DATABASE_URL configured."""


class DatabaseConnectionError(RuntimeError):
    """Raised when establishing or verifying a database connection fails."""


_engine_lock = threading.Lock()
_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None
_configured_url: str | None = None


def build_engine(database_url: str, settings: Settings | None = None) -> Engine:
    """Create a configured SQLAlchemy Engine for PostgreSQL."""
    cfg = settings or get_settings()
    if not database_url or not database_url.strip():
        raise DatabaseNotConfiguredError("DATABASE_URL is not configured.")

    connect_args: dict[str, object] = {}
    if database_url.startswith("postgresql"):
        connect_args["connect_timeout"] = 5

    return create_engine(
        database_url,
        pool_pre_ping=True,
        pool_size=cfg.DB_POOL_SIZE,
        max_overflow=cfg.DB_MAX_OVERFLOW,
        pool_timeout=cfg.DB_POOL_TIMEOUT,
        echo=cfg.DB_ECHO,
        connect_args=connect_args,
    )


def init_engine(settings: Settings | None = None) -> Engine | None:
    """Initialize or return the shared Engine if DATABASE_URL is configured."""
    global _engine, _session_factory, _configured_url
    cfg = settings or get_settings()

    if not cfg.is_database_configured:
        return None

    with _engine_lock:
        if _engine is None or _configured_url != cfg.DATABASE_URL:
            if _engine is not None:
                _engine.dispose()
            assert cfg.DATABASE_URL is not None
            _engine = build_engine(cfg.DATABASE_URL, cfg)
            _session_factory = sessionmaker(
                bind=_engine,
                autocommit=False,
                autoflush=False,
                expire_on_commit=False,
            )
            _configured_url = cfg.DATABASE_URL
        return _engine


def dispose_engine() -> None:
    """Dispose the shared SQLAlchemy Engine and reset session state."""
    global _engine, _session_factory, _configured_url
    with _engine_lock:
        if _engine is not None:
            _engine.dispose()
        _engine = None
        _session_factory = None
        _configured_url = None


def get_session_factory(settings: Settings | None = None) -> sessionmaker[Session]:
    """Return the configured sessionmaker, raising if DATABASE_URL is missing."""
    cfg = settings or get_settings()
    if not cfg.is_database_configured:
        raise DatabaseNotConfiguredError("DATABASE_URL is not configured.")
    init_engine(cfg)
    assert _session_factory is not None
    return _session_factory


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a managed database session per request."""
    try:
        factory = get_session_factory()
    except DatabaseNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is not configured.",
        ) from exc

    session = factory()
    try:
        yield session
    except HTTPException:
        session.rollback()
        raise
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database operation failed due to connectivity or storage error.",
        ) from exc
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def transaction_scope(session: Session) -> Generator[Session, None, None]:
    """Execute a multi-step block atomically, committing or rolling back cleanly."""
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise


def check_database_health(settings: Settings | None = None) -> tuple[str, str | None]:
    """Probe database connectivity honestly without leaking connection credentials.

    Returns a tuple of `(status, detail)` where status is one of:
    - `"connected"`: PostgreSQL responded to `SELECT 1`.
    - `"not_configured"`: `DATABASE_URL` is unset or blank.
    - `"unavailable"`: Connection or query execution failed.
    """
    cfg = settings or get_settings()
    if not cfg.is_database_configured:
        return "not_configured", "DATABASE_URL is not set."

    try:
        engine = init_engine(cfg)
        if engine is None:
            return "not_configured", "DATABASE_URL is not set."
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return "connected", None
    except SQLAlchemyError as exc:
        return "unavailable", f"Database connection failed ({type(exc).__name__})."
    except Exception as exc:  # noqa: BLE001
        return "unavailable", f"Database check error ({type(exc).__name__})."
