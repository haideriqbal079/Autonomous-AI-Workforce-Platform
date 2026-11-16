"""arq enqueue pool for the API process.

The API never executes workflows; it creates rows and enqueues
``run_workflow``/``resume_workflow`` jobs. arq's ``create_pool`` is async, so —
unlike the sync Redis client — the pool is initialized in the app lifespan
(and awaited in tests). One arq pool per process; the worker keeps its own.
"""

from __future__ import annotations

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings

from app.core.config import get_settings

_pool: ArqRedis | None = None


async def init_queue() -> ArqRedis:
    global _pool
    if _pool is None:
        _pool = await create_pool(RedisSettings.from_dsn(get_settings().redis_url))
    return _pool


def get_queue() -> ArqRedis:
    if _pool is None:
        raise RuntimeError("arq queue pool not initialized; call init_queue() first")
    return _pool


async def close_queue() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()  # arq's Redis client alias for aclose
        _pool = None
