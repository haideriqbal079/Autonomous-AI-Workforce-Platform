"""Workflow event emitter: audit_log row + Redis publish per event.

Lives in ``services/`` so both the worker runner and the orchestrator's
store (agent side) can emit without import cycles. ``emit`` persists first;
``publish_audit`` forwards an audit row already persisted as part of a larger
transaction, so replay and live messages always carry the same id.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.db.repositories.research import ResearchRunRepository
from app.db.session import get_session_factory
from app.integrations.events import publish_event
from app.integrations.redis import get_redis


class WorkflowEventEmitter:
    def __init__(self, workflow_id: UUID, actor: str = "orchestrator") -> None:
        self._workflow_id = workflow_id
        self._actor = actor

    async def emit(self, event_type: str, payload: dict[str, Any]) -> None:
        factory = get_session_factory()
        async with factory() as session:
            audit = await ResearchRunRepository(session).append_audit(
                self._workflow_id, self._actor, event_type, payload
            )
            await session.commit()
        await publish_event(
            get_redis(),
            self._workflow_id,
            event_type,
            payload,
            audit_id=audit.id,
            created_at=audit.created_at.isoformat(),
        )

    async def publish_audit(self, event_type: str, payload: dict[str, Any], audit: Any) -> None:
        await publish_event(
            get_redis(),
            self._workflow_id,
            event_type,
            payload,
            audit_id=audit.id,
            created_at=audit.created_at.isoformat(),
        )
