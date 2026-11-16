"""arq enqueue pool for the API process.

The API never executes workflows; it creates rows and enqueues
``run_workflow``/``resume_workflow`` jobs. arq's ``create_pool`` is async, so —
unlike the sync Redis client — the pool is initialized in the app lifespan
(and awaited in tests). One arq pool per process; the worker keeps its own.

Resilience contract: a missing Redis must not hang API startup. Connection is
bounded by ``_QUEUE_CONNECT_TIMEOUT_SECONDS``; on failure the pool stays
``None``, startup continues, and enqueue attempts raise
``QueueNotAvailableError`` (API maps it to 503).
"""

from __future__ import annotations

import asyncio
import logging

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings

from app.core.config import get_settings
from app.core.logging import log_extra

logger = logging.getLogger(__name__)

_QUEUE_CONNECT_TIMEOUT_SECONDS = 10.0

_pool: ArqRedis | None = None


class QueueNotAvailableError(RuntimeError):
    """The arq queue pool is unavailable (Redis unreachable at startup)."""


async def _connect() -> ArqRedis:
    return await asyncio.wait_for(
        create_pool(RedisSettings.from_dsn(get_settings().redis_url)),
        timeout=_QUEUE_CONNECT_TIMEOUT_SECONDS,
    )


async def init_queue() -> ArqRedis | None:
    global _pool
    if _pool is None:
        try:
            _pool = await _connect()
        except (TimeoutError, ConnectionError, OSError) as exc:
            logger.warning(
                "arq queue unavailable at startup; workflow enqueues will fail "
                "until Redis is reachable and the API restarts",
                extra=log_extra(error=str(exc)),
            )
            return None
    return _pool


def get_queue() -> ArqRedis:
    if _pool is None:
        raise QueueNotAvailableError(
            "arq queue pool not initialized (Redis unreachable at startup)"
        )
    return _pool


async def close_queue() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()  # arq's Redis client alias for aclose
        _pool = None
