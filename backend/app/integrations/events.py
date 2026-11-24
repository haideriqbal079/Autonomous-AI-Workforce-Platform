"""Workflow event stream helpers (docs/DATA_MODEL.md contract).

Every meaningful workflow moment is written to ``audit_log`` AND published to
the Redis channel ``wf:{workflow_id}:events``. The API's WebSocket replays the
audit trail first, then forwards live channel messages — deduplication by
audit row id covers events emitted between snapshot and subscribe.

The envelope is a flat JSON object so both producers and the frontend need no
extra schema beyond the keys below.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from redis.asyncio import Redis

from app.core.logging import log_extra

logger = logging.getLogger(__name__)

TERMINAL_EVENTS = (
    "research_completed",
    "research_failed",
    "workflow_completed",
    "workflow_failed",
    "workflow_cancelled",
)

# Event types published on the channel (audit_log.event_type uses the same
# vocabulary so replay and live messages are indistinguishable).
EVENT_WORKFLOW_CREATED = "workflow_created"
EVENT_WORKFLOW_STARTED = "workflow_started"
EVENT_NODE_STARTED = "node_started"
EVENT_NODE_COMPLETED = "node_completed"
EVENT_PLAN_CREATED = "plan_created"
EVENT_TASK_STARTED = "task_started"
EVENT_TASK_COMPLETED = "task_completed"
EVENT_TASK_FAILED = "task_failed"
EVENT_APPROVAL_REQUESTED = "approval_requested"
EVENT_APPROVAL_DECIDED = "approval_decided"
# Mandatory review/QA gate transitions (docs/ARCHITECTURE.md §5).
EVENT_GATE_PASSED = "gate_passed"
EVENT_REVISION_REQUESTED = "revision_requested"
EVENT_GATE_BLOCKED = "gate_blocked"
EVENT_WORKFLOW_COMPLETED = "research_completed"
EVENT_WORKFLOW_FAILED = "research_failed"
EVENT_WORKFLOW_CANCELLED = "workflow_cancelled"


def event_channel(workflow_id: Any) -> str:
    """Redis pub/sub channel for a workflow (id may be UUID or str)."""
    return f"wf:{workflow_id}:events"


async def publish_event(
    redis: Redis[Any],
    workflow_id: Any,
    event_type: str,
    payload: dict[str, Any],
    *,
    audit_id: Any | None = None,
    created_at: str | None = None,
) -> dict[str, Any]:
    """Publish one event envelope; returns what was sent (for tests/logging).

    The audit row is written by the caller first; ``audit_id`` ties the live
    message to it so WebSocket clients can dedupe on replay.
    """
    envelope: dict[str, Any] = {
        "id": str(audit_id) if audit_id is not None else str(uuid.uuid4()),
        "event_type": event_type,
        "payload": payload,
        "created_at": created_at or datetime.now(UTC).isoformat(),
    }
    message = json.dumps(envelope, ensure_ascii=False, default=str)
    receivers = await redis.publish(event_channel(workflow_id), message)
    if receivers == 0:
        # No subscriber right now — fine: the WebSocket replay covers it.
        logger.debug(
            "event published with no subscribers",
            extra=log_extra(workflow_id=str(workflow_id), event_type=event_type),
        )
    return envelope
