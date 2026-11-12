"""Health-check response schema."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel

DatabaseHealthStatus = Literal["connected", "unavailable", "not_configured"]


class HealthResponse(BaseModel):
    """Structured response payload for service health checks."""

    status: str
    service: str
    version: str
    environment: str
    phase: str
    database: DatabaseHealthStatus
    database_detail: str | None = None
    timestamp: datetime
