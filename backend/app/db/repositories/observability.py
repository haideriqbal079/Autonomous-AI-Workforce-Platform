"""Observability repository: cost rollups, audit listing and trace reads.

All Phase 4 observability queries live here so routers/services stay free of
SQL. Cost figures are always computed from persisted ``llm_calls`` rows; a call
whose model had no configured price is surfaced as ``unpriced_calls`` rather
than being guessed into the totals.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import Select, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AgentRun, AuditLog, LlmCall, Project, Task, ToolCall, Workflow


def _sum(column: Any) -> Any:
    return func.coalesce(func.sum(column), 0)


def _unpriced() -> Any:
    return func.coalesce(
        func.sum(case((LlmCall.cost_usd.is_(None), 1), else_=0)), 0
    )


class ObservabilityRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def workflow_ids_for_owner(self, owner_id: UUID) -> list[UUID]:
        """Workflow ids a non-workspace role may observe (their own projects)."""
        result = await self._session.execute(
            select(Workflow.id)
            .join(Project, Project.id == Workflow.project_id)
            .where(Project.owner_id == owner_id)
        )
        return list(result.scalars())

    @staticmethod
    def _filters(
        workflow_id: UUID | None, workflow_ids: list[UUID] | None
    ) -> list[Any]:
        filters: list[Any] = [LlmCall.status == "success"]
        if workflow_id is not None:
            filters.append(LlmCall.workflow_id == workflow_id)
        elif workflow_ids is not None:
            filters.append(LlmCall.workflow_id.in_(workflow_ids))
        return filters

    async def cost_summary(
        self,
        *,
        workflow_id: UUID | None = None,
        workflow_ids: list[UUID] | None = None,
    ) -> dict[str, Any]:
        """Totals plus model/agent/workflow breakdowns for one scope.

        ``workflow_ids=None`` means workspace-wide; an empty list is a valid
        scope (a developer who owns nothing) and must not become "all rows".
        """
        filters = self._filters(workflow_id, workflow_ids)
        totals = (
            await self._session.execute(
                select(
                    func.count(LlmCall.id),
                    _sum(LlmCall.prompt_tokens),
                    _sum(LlmCall.completion_tokens),
                    _sum(LlmCall.cost_usd),
                    _unpriced(),
                ).where(*filters)
            )
        ).one()

        by_model_stmt: Select[Any] = (
            select(
                LlmCall.model.label("key"),
                func.count(LlmCall.id).label("calls"),
                _sum(LlmCall.prompt_tokens).label("prompt_tokens"),
                _sum(LlmCall.completion_tokens).label("completion_tokens"),
                _sum(LlmCall.cost_usd).label("cost_usd"),
                _unpriced().label("unpriced_calls"),
            )
            .where(*filters)
            .group_by(LlmCall.model)
            .order_by(_sum(LlmCall.cost_usd).desc(), LlmCall.model)
        )
        by_model = list((await self._session.execute(by_model_stmt)).all())

        agent_key = func.coalesce(AgentRun.agent, "project_manager")
        by_agent_stmt = (
            select(
                agent_key.label("key"),
                func.count(LlmCall.id).label("calls"),
                _sum(LlmCall.prompt_tokens).label("prompt_tokens"),
                _sum(LlmCall.completion_tokens).label("completion_tokens"),
                _sum(LlmCall.cost_usd).label("cost_usd"),
                _unpriced().label("unpriced_calls"),
            )
            .select_from(LlmCall)
            .outerjoin(AgentRun, AgentRun.id == LlmCall.agent_run_id)
            .where(*filters)
            .group_by(agent_key)
            .order_by(_sum(LlmCall.cost_usd).desc(), agent_key)
        )
        by_agent = list((await self._session.execute(by_agent_stmt)).all())

        by_workflow: list[Any] = []
        if workflow_id is None:
            by_workflow_stmt = (
                select(
                    Workflow.id.label("key"),
                    Workflow.goal.label("label"),
                    func.count(LlmCall.id).label("calls"),
                    _sum(LlmCall.prompt_tokens).label("prompt_tokens"),
                    _sum(LlmCall.completion_tokens).label("completion_tokens"),
                    _sum(LlmCall.cost_usd).label("cost_usd"),
                    _unpriced().label("unpriced_calls"),
                )
                .select_from(LlmCall)
                .join(Workflow, Workflow.id == LlmCall.workflow_id)
                .where(*filters)
                .group_by(Workflow.id, Workflow.goal)
                .order_by(_sum(LlmCall.cost_usd).desc(), Workflow.id)
            )
            by_workflow = list((await self._session.execute(by_workflow_stmt)).all())

        return {
            "calls": int(totals[0]),
            "prompt_tokens": int(totals[1]),
            "completion_tokens": int(totals[2]),
            "cost_usd": float(totals[3] or 0.0),
            "unpriced_calls": int(totals[4]),
            "by_model": by_model,
            "by_agent": by_agent,
            "by_workflow": by_workflow,
        }

    async def list_audit_events(
        self,
        *,
        workflow_id: UUID | None = None,
        workflow_ids: list[UUID] | None = None,
        actor: str | None = None,
        event_type: str | None = None,
        limit: int = 100,
        offset: int = 0,
        ascending: bool = False,
    ) -> tuple[list[AuditLog], int]:
        filters: list[Any] = []
        if workflow_id is not None:
            filters.append(AuditLog.workflow_id == workflow_id)
        elif workflow_ids is not None:
            # Workspace-wide events (workflow_id IS NULL: logins, role changes)
            # belong to no owner and are only shown to workspace readers.
            filters.append(AuditLog.workflow_id.in_(workflow_ids))
        if actor:
            filters.append(AuditLog.actor == actor)
        if event_type:
            filters.append(AuditLog.event_type == event_type)

        order = AuditLog.created_at.asc() if ascending else AuditLog.created_at.desc()
        stmt = (
            select(AuditLog)
            .where(*filters)
            .order_by(order, AuditLog.id)
            .limit(limit)
            .offset(offset)
        )
        rows = list((await self._session.execute(stmt)).scalars())
        total = (
            await self._session.execute(
                select(func.count()).select_from(AuditLog).where(*filters)
            )
        ).scalar_one()
        return rows, int(total)

    async def list_llm_calls(self, workflow_id: UUID) -> list[LlmCall]:
        result = await self._session.execute(
            select(LlmCall)
            .where(LlmCall.workflow_id == workflow_id)
            .order_by(LlmCall.created_at, LlmCall.id)
        )
        return list(result.scalars())

    async def list_tool_calls(self, workflow_id: UUID) -> list[ToolCall]:
        result = await self._session.execute(
            select(ToolCall)
            .join(AgentRun, AgentRun.id == ToolCall.agent_run_id)
            .join(Task, Task.id == AgentRun.task_id)
            .where(Task.workflow_id == workflow_id)
            .order_by(ToolCall.created_at, ToolCall.id)
        )
        return list(result.scalars())
