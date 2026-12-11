"""Durable tool-call audit: ``tool_calls`` rows plus append-only ``audit_log``.

``tool_calls`` requires an ``agent_run_id`` (FK), so calls made outside a task
attempt (planning-time or direct agent use) still land in ``audit_log`` with the
redacted args digest and timing. Raw arguments are never stored.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.shared.tool_registry import ToolCallContext
from app.core.tracing import new_span_id, trace_id_for_workflow
from app.db.models import AuditLog, ToolCall


class DbToolAuditSink:
    def __init__(
        self, session_factory: async_sessionmaker[AsyncSession]
    ) -> None:
        self._session_factory = session_factory

    async def __call__(
        self,
        context: ToolCallContext,
        server: str,
        tool_name: str,
        args_digest: str | None,
        status: str,
        duration_ms: int | None,
    ) -> None:
        qualified = f"{server}/{tool_name}"[:200]
        trace_id = (
            trace_id_for_workflow(context.workflow_id)
            if context.workflow_id is not None
            else None
        )
        span_id = new_span_id()
        payload: dict[str, Any] = {
            "server": server,
            "tool": tool_name,
            "args_digest": args_digest,
            "status": status,
            "duration_ms": duration_ms,
        }
        if context.task_id is not None:
            payload["task_id"] = str(context.task_id)
        if span_id:
            payload["span_id"] = span_id
        async with self._session_factory() as session:
            if context.agent_run_id is not None:
                session.add(
                    ToolCall(
                        agent_run_id=context.agent_run_id,
                        tool_name=qualified,
                        args_digest=args_digest,
                        result_status=status,
                        duration_ms=duration_ms,
                        trace_id=trace_id,
                        span_id=span_id,
                    )
                )
            session.add(
                AuditLog(
                    workflow_id=context.workflow_id,
                    actor=context.agent,
                    event_type="tool_called",
                    payload=payload,
                    trace_id=trace_id,
                )
            )
            await session.commit()
