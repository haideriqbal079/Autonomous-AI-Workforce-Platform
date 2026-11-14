from typing import Any

from pydantic import BaseModel, ConfigDict


class DependencyStatus(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    ok: bool
    detail: str | None = None


class HealthResponse(BaseModel):
    status: str  # "ok" | "degraded"
    environment: str
    version: str
    dependencies: list[DependencyStatus]


class ReadinessResponse(BaseModel):
    status: str
    checks: dict[str, Any]
