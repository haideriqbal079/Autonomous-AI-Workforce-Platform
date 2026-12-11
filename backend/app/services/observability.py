"""Observability service: per-workflow costs, audit browsing and traces.

Authorization mirrors the rest of the platform: managers/admins/viewers see the
whole workspace; developers only observe workflows inside projects they own.
Workflow-scoped reads use the same 404-not-403 ownership rule as the workflow
detail endpoint, so an inaccessible id never reveals that it exists.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import Principal
from app.core.tracing import trace_id_for_workflow
from app.db.repositories.observability import ObservabilityRepository
from app.db.session import get_session_factory
from app.schemas.observability import (
    AuditEventList,
    AuditEventRead,
    CostBreakdown,
    CostSummary,
    LlmCallRead,
    ToolCallRead,
    WorkflowTrace,
)
from app.services.workflows import WorkflowService


def _breakdown(row: Any, *, label: str | None = None) -> CostBreakdown:
    prompt = int(row.prompt_tokens or 0)
    completion = int(row.completion_tokens or 0)
    return CostBreakdown(
        key=str(row.key),
        label=label,
        calls=int(row.calls or 0),
        prompt_tokens=prompt,
        completion_tokens=completion,
        total_tokens=prompt + completion,
        cost_usd=float(row.cost_usd or 0.0),
        unpriced_calls=int(row.unpriced_calls or 0),
    )


class ObservabilityService:
    async def cost_summary(
        self,
        *,
        workflow_id: UUID | None = None,
        principal: Principal | None = None,
    ) -> CostSummary:
        """LLM cost summary for one workflow or the caller's visible workspace."""
        async with get_session_factory()() as session:
            repo = ObservabilityRepository(session)
            if workflow_id is not None:
                await WorkflowService().assert_workflow_access(
                    workflow_id, principal=principal
                )
                scope: list[UUID] | None = None
            else:
                scope = await _visible_workflow_ids(session, repo, principal)
                if scope == []:
                    return _empty_summary(workflow_id)
            data = await repo.cost_summary(workflow_id=workflow_id, workflow_ids=scope)
        return CostSummary(
            scope="workflow" if workflow_id is not None else "workspace",
            workflow_id=workflow_id,
            calls=data["calls"],
            prompt_tokens=data["prompt_tokens"],
            completion_tokens=data["completion_tokens"],
            total_tokens=data["prompt_tokens"] + data["completion_tokens"],
            cost_usd=data["cost_usd"],
            unpriced_calls=data["unpriced_calls"],
            by_model=[_breakdown(row) for row in data["by_model"]],
            by_agent=[_breakdown(row) for row in data["by_agent"]],
            by_workflow=[
                _breakdown(row, label=row.label) for row in data["by_workflow"]
            ],
        )

    async def list_audit_events(
        self,
        *,
        workflow_id: UUID | None = None,
        actor: str | None = None,
        event_type: str | None = None,
        limit: int = 100,
        offset: int = 0,
        principal: Principal | None = None,
    ) -> AuditEventList:
        async with get_session_factory()() as session:
            repo = ObservabilityRepository(session)
            if workflow_id is not None:
                await WorkflowService().assert_workflow_access(
                    workflow_id, principal=principal
                )
                scope: list[UUID] | None = None
            else:
                scope = await _visible_workflow_ids(session, repo, principal)
                if scope == []:
                    return AuditEventList(items=[], total=0)
            rows, total = await repo.list_audit_events(
                workflow_id=workflow_id,
                workflow_ids=scope,
                actor=actor,
                event_type=event_type,
                limit=limit,
                offset=offset,
            )
        return AuditEventList(
            items=[AuditEventRead.model_validate(row, from_attributes=True) for row in rows],
            total=total,
        )

    async def workflow_trace(
        self, workflow_id: UUID, *, principal: Principal | None = None
    ) -> WorkflowTrace:
        """Every persisted LLM/tool/audit step of a workflow, in time order."""
        await WorkflowService().assert_workflow_access(workflow_id, principal=principal)
        async with get_session_factory()() as session:
            repo = ObservabilityRepository(session)
            llm_calls = await repo.list_llm_calls(workflow_id)
            tool_calls = await repo.list_tool_calls(workflow_id)
            audit_rows, _total = await repo.list_audit_events(
                workflow_id=workflow_id, limit=10_000, ascending=True
            )
        return WorkflowTrace(
            workflow_id=workflow_id,
            trace_id=trace_id_for_workflow(workflow_id),
            llm_calls=[
                LlmCallRead.model_validate(row, from_attributes=True) for row in llm_calls
            ],
            tool_calls=[
                ToolCallRead.model_validate(row, from_attributes=True) for row in tool_calls
            ],
            audit_events=[
                AuditEventRead.model_validate(row, from_attributes=True)
                for row in audit_rows
            ],
        )


async def _visible_workflow_ids(
    session: AsyncSession,
    repo: ObservabilityRepository,
    principal: Principal | None,
) -> list[UUID] | None:
    """``None`` = workspace-wide; an explicit list scopes to owned workflows."""
    if principal is None or principal.sees_whole_workspace:
        return None
    return await repo.workflow_ids_for_owner(principal.id)


def _empty_summary(workflow_id: UUID | None) -> CostSummary:
    return CostSummary(
        scope="workflow" if workflow_id is not None else "workspace",
        workflow_id=workflow_id,
        calls=0,
        prompt_tokens=0,
        completion_tokens=0,
        total_tokens=0,
        cost_usd=0.0,
        unpriced_calls=0,
    )
