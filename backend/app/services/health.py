"""Liveness/readiness dependency checks (Postgres, Redis) used by the health API."""

import logging

from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.db.session import get_session_factory
from app.integrations.redis import get_redis
from app.schemas.health import DependencyStatus

logger = logging.getLogger(__name__)


async def check_database() -> DependencyStatus:
    try:
        factory = get_session_factory()
        async with factory() as session:
            await session.execute(text("SELECT 1"))
        return DependencyStatus(name="postgres", ok=True)
    except (SQLAlchemyError, OSError) as exc:
        logger.warning("postgres health check failed: %s", exc)
        return DependencyStatus(name="postgres", ok=False, detail=str(exc.__class__.__name__))


async def check_redis() -> DependencyStatus:
    try:
        pong = await get_redis().ping()
        return DependencyStatus(name="redis", ok=bool(pong))
    except (RedisError, OSError) as exc:
        logger.warning("redis health check failed: %s", exc)
        return DependencyStatus(name="redis", ok=False, detail=str(exc.__class__.__name__))


async def check_worker() -> DependencyStatus:
    """Check arq's expiring heartbeat so Redis alone cannot imply worker readiness."""
    try:
        redis = get_redis()
        heartbeat = await redis.get("arq:queue:health-check")
        ttl = await redis.ttl("arq:queue:health-check") if heartbeat else -2
        if heartbeat and ttl > 0:
            return DependencyStatus(name="worker", ok=True)
        return DependencyStatus(
            name="worker", ok=False, detail="No active arq worker heartbeat"
        )
    except (RedisError, OSError) as exc:
        logger.warning("worker health check failed: %s", exc)
        return DependencyStatus(name="worker", ok=False, detail=exc.__class__.__name__)


async def collect_dependencies() -> list[DependencyStatus]:
    checks = [await check_database(), await check_redis(), await check_worker()]
    return checks
