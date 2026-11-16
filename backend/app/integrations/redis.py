"""Async Redis client lifecycle (cache, queue backend for arq, event pub/sub).

Mirrors the engine lifecycle in ``app.db.session``: created in the app lifespan
or explicitly in tests, stored in module state, closed on shutdown.
"""

from __future__ import annotations

from typing import Any

from redis.asyncio import ConnectionPool, Redis

from app.core.config import get_settings

_pool: ConnectionPool[Any] | None = None
_client: Redis[Any] | None = None


def init_redis() -> Redis[Any]:
    global _pool, _client
    if _client is None:
        _pool = ConnectionPool.from_url(get_settings().redis_url, decode_responses=True)
        _client = Redis(connection_pool=_pool)
    return _client


def get_redis() -> Redis[Any]:
    if _client is None:
        init_redis()
    return _client  # type: ignore[return-value]


async def close_redis() -> None:
    global _pool, _client
    if _client is not None:
        # aclose() is the current API (close() is deprecated since redis 5.0.1);
        # types-redis 4.6 stubs predate it, hence the narrow ignore.
        await _client.aclose()  # type: ignore[attr-defined]
    if _pool is not None:
        await _pool.disconnect()
    _client = None
    _pool = None
