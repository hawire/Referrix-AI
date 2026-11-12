"""Health-check response schema."""

from datetime import datetime
from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Structured response payload for service health checks."""

    status: str
    service: str
    version: str
    environment: str
    phase: str
    database: str
    timestamp: datetime
