"""Unit tests: arq queue pool degradation.

Regression guard: an unreachable Redis must NOT hang API startup or crash it —
``init_queue`` bounds its connect attempt, logs, and returns ``None``; enqueue
paths raise ``QueueNotAvailableError`` which the API maps to 503.
"""

import asyncio

import pytest

from app.core.config import get_settings
from app.integrations import queue as queue_module


@pytest.fixture(autouse=True)
def reset_queue_pool():
    queue_module._pool = None
    yield
    queue_module._pool = None


async def test_init_queue_returns_none_when_redis_unreachable(monkeypatch) -> None:
    """Bounded connect fails even when a local Redis service is running."""
    monkeypatch.setattr(queue_module, "_QUEUE_CONNECT_TIMEOUT_SECONDS", 0.5)
    monkeypatch.setattr(get_settings(), "redis_url", "redis://127.0.0.1:1/0")
    result = await queue_module.init_queue()
    assert result is None
    assert queue_module._pool is None


async def test_get_queue_raises_typed_error_when_unavailable() -> None:
    with pytest.raises(queue_module.QueueNotAvailableError):
        queue_module.get_queue()


async def test_connect_timeout_is_enforced(monkeypatch) -> None:
    """The wait_for bound actually caps the create_pool await."""
    monkeypatch.setattr(queue_module, "_QUEUE_CONNECT_TIMEOUT_SECONDS", 0.2)

    async def hang(*_args: object) -> object:
        await asyncio.sleep(30)
        return object()

    monkeypatch.setattr(queue_module, "create_pool", hang)  # type: ignore[arg-type]
    result = await queue_module.init_queue()
    assert result is None
