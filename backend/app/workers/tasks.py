"""Background task functions for the arq worker.

Phase 0 ships infrastructure smoke tasks only. Workflow execution tasks
(``run_workflow``, ``resume_workflow``) arrive with Phase 1.
"""

import logging
from typing import Any

from sqlalchemy import text

from app.core.logging import log_extra, setup_logging
from app.db.session import get_session_factory, init_engine
from app.integrations.redis import close_redis, init_redis

logger = logging.getLogger(__name__)


async def ping(ctx: dict[str, Any]) -> str:
    """Trivial round-trip: proves the queue loop works end to end."""
    return "pong"


async def check_database(ctx: dict[str, Any]) -> bool:
    """Worker-side DB reachability probe (used by ops and tests)."""
    async with get_session_factory()() as session:
        result = await session.execute(text("SELECT 1"))
        return bool(result.scalar_one())


async def startup(ctx: dict[str, Any]) -> None:
    setup_logging()
    init_engine()
    init_redis()
    logger.info("worker started", extra=log_extra(worker_id=ctx.get("worker_id", "unknown")))


async def shutdown(ctx: dict[str, Any]) -> None:
    await close_redis()
    logger.info("worker stopped")
