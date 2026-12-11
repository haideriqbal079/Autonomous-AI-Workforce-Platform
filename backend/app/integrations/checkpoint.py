"""LangGraph Postgres checkpoint saver lifecycle.

One shared ``AsyncPostgresSaver`` per process (API tests / worker), mirroring
the engine and Redis lifecycles. Checkpoint tables are created by the library
(``setup()``) and tracked in the Alembic lineage (migration 0003), so at
runtime ``setup()`` is an idempotent no-op.

Resume contract (docs/DATA_MODEL.md): the thread id is the workflow id, so a
killed run resumes from its last checkpoint by invoking the graph with a
``None`` input against the same thread.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from app.core.config import get_settings
from app.core.logging import log_extra

logger = logging.getLogger(__name__)

_pool: AsyncConnectionPool[AsyncConnection[dict[str, Any]]] | None = None
_saver: AsyncPostgresSaver | None = None


def checkpoint_database_url() -> str:
    """The SQLAlchemy URL rewritten for psycopg (libpq) consumers."""
    url = get_settings().database_url
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


def build_serde(state_types: Sequence[type]) -> JsonPlusSerializer:
    """Serializer that may reconstruct the given agent-state types from
    checkpoints (msgpack allowlist). Without it, deserializing our Pydantic
    state objects warns today and will be rejected in a future langgraph."""
    return JsonPlusSerializer(allowed_msgpack_modules=list(state_types))


async def init_checkpointer(*, serde: JsonPlusSerializer | None = None) -> AsyncPostgresSaver:
    """Create (once) the shared checkpoint pool + saver and ensure tables exist.

    ``serde`` is the checkpoint serializer; pass ``build_serde(<state types>)``
    from the process that will read checkpoints back.
    """
    global _pool, _saver
    if _saver is None:
        _pool = AsyncConnectionPool(
            checkpoint_database_url(),
            min_size=1,
            max_size=5,
            open=False,
            kwargs={"autocommit": True},
        )
        await _pool.open()
        _saver = AsyncPostgresSaver(_pool, serde=serde)
        await _saver.setup()  # idempotent; tables also created by migration 0003
        logger.info("langgraph checkpointer ready", extra=log_extra(thread_key="workflow id"))
    return _saver


def get_checkpointer() -> AsyncPostgresSaver:
    if _saver is None:
        raise RuntimeError("checkpointer not initialized; call init_checkpointer() first")
    return _saver


async def close_checkpointer() -> None:
    global _pool, _saver
    if _saver is not None:
        _saver = None  # _saver.conn IS the pool; closing it below is enough
    if _pool is not None:
        await _pool.close()
        _pool = None
