"""Health endpoints.

- ``/api/health``    liveness: process is up (no dependency calls).
- ``/api/health/ready``  readiness: verifies Postgres and Redis reachability.
"""

from fastapi import APIRouter

from app import __version__
from app.core.config import get_settings
from app.schemas.health import DependencyStatus, HealthResponse, ReadinessResponse
from app.services.health import collect_dependencies

router = APIRouter(prefix="/api/health", tags=["health"])


@router.get("", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        environment=get_settings().environment,
        version=__version__,
        dependencies=[],
    )


@router.get("/ready", response_model=ReadinessResponse)
async def readiness() -> ReadinessResponse:
    checks: list[DependencyStatus] = await collect_dependencies()
    ok = all(c.ok for c in checks)
    return ReadinessResponse(
        status="ok" if ok else "degraded",
        checks={c.name: {"ok": c.ok, "detail": c.detail} for c in checks},
    )
