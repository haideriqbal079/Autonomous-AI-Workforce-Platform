"""Distributed workflow lock (docs/DATA_MODEL.md: ``lock:wf:{workflow_id}``).

Guarantees a single worker executes one workflow at a time, which is what
keeps checkpoint writes consistent. Tokens identify the owner; renewal and
release are compare-and-set scripts so an expired-and-retaken lock is never
released by the previous (zombie) owner.
"""

from __future__ import annotations

from typing import Any

from redis.asyncio import Redis

_LOCK_TTL_SECONDS = 180
_RENEW_INTERVAL_SECONDS = 60

# KEYS[1]=lock key, ARGV[1]=owner token, ARGV[2]=ttl
_RELEASE_SCRIPT = """
if redis.call('get', KEYS[1]) == ARGV[1] then
    return redis.call('del', KEYS[1])
end
return 0
"""

# Same pattern, but refresh the TTL instead of deleting.
_RENEW_SCRIPT = """
if redis.call('get', KEYS[1]) == ARGV[1] then
    return redis.call('expire', KEYS[1], ARGV[2])
end
return 0
"""


def workflow_lock_key(workflow_id: Any) -> str:
    """Redis key of the distributed lock for a workflow (id may be UUID or str)."""
    return f"lock:wf:{workflow_id}"


def lock_ttl() -> int:
    return _LOCK_TTL_SECONDS


def renew_interval() -> float:
    return _RENEW_INTERVAL_SECONDS


async def acquire_workflow_lock(
    redis: Redis[Any], workflow_id: Any, token: str, *, ttl_seconds: int | None = None
) -> bool:
    """Take the workflow lock if free; False means another worker owns it."""
    return bool(
        await redis.set(
            workflow_lock_key(workflow_id),
            token,
            nx=True,
            ex=ttl_seconds or _LOCK_TTL_SECONDS,
        )
    )


async def release_workflow_lock(redis: Redis[Any], workflow_id: Any, token: str) -> bool:
    """Release only if still owned by ``token`` (CAS delete)."""
    result = await redis.eval(  # type: ignore[no-untyped-call]
        _RELEASE_SCRIPT, 1, workflow_lock_key(workflow_id), token
    )
    return bool(result)


async def renew_workflow_lock(
    redis: Redis[Any], workflow_id: Any, token: str, *, ttl_seconds: int | None = None
) -> bool:
    """Extend the lock only if still owned by ``token`` (CAS expire)."""
    result = await redis.eval(  # type: ignore[no-untyped-call]
        _RENEW_SCRIPT,
        1,
        workflow_lock_key(workflow_id),
        token,
        ttl_seconds or _LOCK_TTL_SECONDS,
    )
    return bool(result)
