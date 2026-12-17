"""Repository for the research run chain (workflows/tasks/agent_runs/llm_calls/
artifacts). All research DB access lives here — routers and services never
write raw SQL (REPO_STRUCTURE boundary rule)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.shared.tracking import LlmCallRecord
from app.core.logging import log_extra
from app.core.tracing import trace_id_for_workflow
from app.db.models import (
    AgentRun,
    Artifact,
    AuditLog,
    Dataset,
    LlmCall,
    Project,
    Task,
    TaskArtifact,
    Workflow,
)

logger = logging.getLogger(__name__)


class ResearchRunRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_workflow(
        self,
        project_id: UUID,
        goal: str,
        *,
        status: str = "running",
        inputs: dict[str, Any] | None = None,
        budget: dict[str, Any] | None = None,
    ) -> Workflow:
        workflow = Workflow(
            project_id=project_id,
            goal=goal,
            status=status,
            inputs=inputs or {},
            budget=budget or {},
        )
        self._session.add(workflow)
        await self._session.flush()
        return workflow

    async def create_task(self, workflow_id: UUID, question: str) -> Task:
        task = Task(
            workflow_id=workflow_id,
            title=f"Research: {question[:80]}",
            description=question,
            acceptance_criteria=["Report is structured and validated", "No fabricated sources"],
            assigned_agent="research_analyst",
            status="running",
        )
        self._session.add(task)
        await self._session.flush()
        return task

    async def get_workflow(self, workflow_id: UUID) -> Workflow | None:
        return await self._session.get(Workflow, workflow_id)

    async def list_workflows(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        owner_id: UUID | None = None,
        project_id: UUID | None = None,
    ) -> tuple[list[Workflow], int]:
        """Return recent workflows scoped to projects visible to the caller."""
        conditions = []
        if owner_id is not None:
            conditions.append(Project.owner_id == owner_id)
        if project_id is not None:
            conditions.append(Workflow.project_id == project_id)

        items = list(
            (
                await self._session.execute(
                    select(Workflow)
                    .join(Project, Project.id == Workflow.project_id)
                    .where(*conditions)
                    .order_by(Workflow.created_at.desc(), Workflow.id.desc())
                    .limit(limit)
                    .offset(offset)
                )
            )
            .scalars()
            .all()
        )
        total = (
            await self._session.execute(
                select(func.count(Workflow.id))
                .join(Project, Project.id == Workflow.project_id)
                .where(*conditions)
            )
        ).scalar_one()
        return items, total

    async def get_first_task(self, workflow_id: UUID) -> Task | None:
        result = await self._session.execute(
            select(Task).where(Task.workflow_id == workflow_id).order_by(Task.created_at).limit(1)
        )
        return result.scalar_one_or_none()

    async def get_running_agent_run(self, workflow_id: UUID) -> AgentRun | None:
        """The in-flight agent run for a workflow (resume picks up its tokens)."""
        result = await self._session.execute(
            select(AgentRun)
            .join(Task, AgentRun.task_id == Task.id)
            .where(Task.workflow_id == workflow_id, AgentRun.status == "running")
            .order_by(AgentRun.created_at)
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def set_workflow_status(self, workflow_id: UUID, status: str) -> None:
        workflow = await self.get_workflow(workflow_id)
        if workflow is None:
            raise LookupError(f"workflow {workflow_id} disappeared mid-flight")
        workflow.status = status

    async def set_task_status(self, task_id: UUID, status: str) -> None:
        task = await self._session.get(Task, task_id)
        if task is None:
            raise LookupError(f"task {task_id} disappeared mid-flight")
        task.status = status

    async def append_audit(
        self, workflow_id: UUID | None, actor: str, event_type: str, payload: dict[str, Any]
    ) -> AuditLog:
        audit = AuditLog(
            workflow_id=workflow_id,
            actor=actor,
            event_type=event_type,
            payload=payload,
            # Every workflow event belongs to that workflow's deterministic
            # trace; security events (no workflow) stay untraced.
            trace_id=trace_id_for_workflow(workflow_id) if workflow_id else None,
        )
        self._session.add(audit)
        await self._session.flush()
        return audit

    async def list_audit_events(self, workflow_id: UUID) -> list[AuditLog]:
        result = await self._session.execute(
            select(AuditLog)
            .where(AuditLog.workflow_id == workflow_id)
            .order_by(AuditLog.created_at, AuditLog.id)
        )
        return list(result.scalars())

    async def get_artifact(self, workflow_id: UUID, artifact_id: UUID) -> Artifact | None:
        """One artifact scoped to its workflow (prevents cross-workflow reads)."""
        result = await self._session.execute(
            select(Artifact).where(
                Artifact.id == artifact_id,
                Artifact.workflow_id == workflow_id,
            )
        )
        artifact: Artifact | None = result.scalar_one_or_none()
        return artifact

    async def get_workflow_detail(self, workflow_id: UUID) -> dict[str, Any] | None:
        """Everything the detail endpoint renders, in one query round."""
        workflow = await self.get_workflow(workflow_id)
        if workflow is None:
            return None
        tasks = list(
            (
                await self._session.execute(
                    select(Task).where(Task.workflow_id == workflow_id).order_by(Task.created_at)
                )
            ).scalars()
        )
        agent_runs = list(
            (
                await self._session.execute(
                    # .in_([]) renders a false condition when tasks is empty.
                    select(AgentRun)
                    .where(AgentRun.task_id.in_([t.id for t in tasks]))
                    .order_by(AgentRun.started_at, AgentRun.created_at)
                )
            ).scalars()
        )
        artifacts = list(
            (
                await self._session.execute(
                    select(Artifact)
                    .where(Artifact.workflow_id == workflow_id)
                    .order_by(Artifact.created_at)
                )
            ).scalars()
        )
        datasets = list(
            (
                await self._session.execute(
                    select(Dataset)
                    .where(Dataset.workflow_id == workflow_id)
                    .order_by(Dataset.created_at, Dataset.name)
                )
            ).scalars()
        )
        plan_artifact = next(
            (artifact for artifact in reversed(artifacts) if artifact.kind == "plan"), None
        )
        calls, prompt_tokens, completion_tokens, cost_usd = (
            await self._session.execute(
                select(
                    func.count(LlmCall.id),
                    func.coalesce(func.sum(LlmCall.prompt_tokens), 0),
                    func.coalesce(func.sum(LlmCall.completion_tokens), 0),
                    func.coalesce(func.sum(LlmCall.cost_usd), 0),
                ).where(
                    # Workflow-level attribution covers task calls AND
                    # planning-time calls (no agent run) alike.
                    LlmCall.workflow_id == workflow_id,
                    LlmCall.status == "success",
                )
            )
        ).one()
        return {
            "workflow": workflow,
            "tasks": tasks,
            "agent_runs": agent_runs,
            "artifacts": artifacts,
            "datasets": datasets,
            "plan_artifact": plan_artifact,
            "usage": {
                "calls": int(calls),
                "prompt_tokens": int(prompt_tokens),
                "completion_tokens": int(completion_tokens),
                "total_tokens": int(prompt_tokens) + int(completion_tokens),
                "cost_usd": float(cost_usd or 0.0),
            },
        }

    async def create_agent_run(self, task_id: UUID) -> AgentRun:
        agent_run = AgentRun(
            task_id=task_id,
            agent="research_analyst",
            status="running",
            started_at=datetime.now(UTC),
        )
        self._session.add(agent_run)
        await self._session.flush()
        return agent_run

    async def record_llm_call(
        self,
        agent_run_id: UUID | None,
        record: LlmCallRecord,
        *,
        workflow_id: UUID | None = None,
    ) -> None:
        self._session.add(
            LlmCall(
                agent_run_id=agent_run_id,
                workflow_id=workflow_id,
                provider=record.provider,
                model=record.model,
                prompt_tokens=record.prompt_tokens,
                completion_tokens=record.completion_tokens,
                cost_usd=record.cost_usd,
                latency_ms=record.latency_ms,
                status=record.status,
                error=record.error,
                trace_id=record.trace_id
                or (trace_id_for_workflow(workflow_id) if workflow_id else None),
                span_id=record.span_id,
                parent_span_id=record.parent_span_id,
            )
        )

    async def create_report_artifact(
        self, workflow_id: UUID, task_id: UUID, path: str, summary: str
    ) -> Artifact:
        artifact = Artifact(
            workflow_id=workflow_id,
            kind="report",
            path=path,
            summary=summary[:1000],
            created_by_agent="research_analyst",
        )
        self._session.add(artifact)
        await self._session.flush()
        self._session.add(TaskArtifact(task_id=task_id, artifact_id=artifact.id, role="output"))
        return artifact

    async def finish_run(
        self,
        *,
        agent_run: AgentRun,
        task: Task,
        workflow: Workflow,
        success: bool,
        token_usage: dict[str, int] | None = None,
        error: str | None = None,
        audit_payload: dict[str, Any] | None = None,
    ) -> AuditLog:
        """Set final statuses + audit trail inside the caller's transaction."""
        now = datetime.now(UTC)
        if success:
            agent_run.status = "success"
            agent_run.token_usage = token_usage or {}
            task.status = "done"
            workflow.status = "completed"
            event = "research_completed"
        else:
            agent_run.status = "failed"
            agent_run.error = (error or "unknown error")[:2000]
            task.status = "failed"
            workflow.status = "failed"
            event = "research_failed"
        agent_run.finished_at = now
        audit = AuditLog(
            workflow_id=workflow.id,
            actor="research_analyst",
            event_type=event,
            payload=audit_payload or {},
            trace_id=trace_id_for_workflow(workflow.id),
        )
        self._session.add(audit)
        await self._session.flush()
        logger.info(
            "research run finished",
            extra=log_extra(workflow_id=str(workflow.id), success=success, event=event),
        )
        return audit
