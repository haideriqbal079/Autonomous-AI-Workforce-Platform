"""Repository for orchestration state (plan artifacts, task DAG, approvals).

All Phase 2 DB access lives here — the orchestrator store and the approval
service call this repository; no raw SQL elsewhere (REPO_STRUCTURE rule).
Idempotent operations are keyed so a re-executed graph node (LangGraph
re-runs interrupt-carrying nodes on resume) never duplicates rows.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select

from app.core.logging import log_extra
from app.db.models import (
    AgentRun,
    Approval,
    Artifact,
    AuditLog,
    LlmCall,
    Project,
    Task,
    TaskArtifact,
    Workflow,
)
from app.db.repositories.research import ResearchRunRepository

logger = logging.getLogger(__name__)

NON_STARTED_STATUSES = ("pending", "ready")
SUPERSEDED_STATUS = "superseded"


class OrchestrationRepository:
    def __init__(self, session: Any) -> None:  # AsyncSession
        self._session = session
        self._research = ResearchRunRepository(session)

    # -- audit (delegated) --------------------------------------------------

    async def get_workflow(self, workflow_id: UUID) -> Workflow | None:
        return await self._research.get_workflow(workflow_id)

    async def append_audit(
        self, workflow_id: UUID, actor: str, event_type: str, payload: dict[str, Any]
    ) -> AuditLog:
        return await self._research.append_audit(workflow_id, actor, event_type, payload)

    async def list_audit_events(self, workflow_id: UUID) -> list[AuditLog]:
        return await self._research.list_audit_events(workflow_id)

    # -- plan persistence ---------------------------------------------------

    async def plan_artifact_version_exists(self, workflow_id: UUID, version: int) -> bool:
        result = await self._session.execute(
            select(func.count())
            .select_from(Artifact)
            .where(
                Artifact.workflow_id == workflow_id,
                Artifact.kind == "plan",
                Artifact.version == version,
            )
        )
        return bool(result.scalar_one())

    async def persist_plan(
        self,
        workflow_id: UUID,
        *,
        revision: int,
        path: str,
        strategy_summary: str,
        task_rows: list[dict[str, Any]],
    ) -> list[Task]:
        """Write plan artifact (version = revision) + the task projection.

        ``task_rows``: dicts with title/description/acceptance_criteria/
        assigned_agent/depends_on (UUIDs resolved by the caller). Pre-existing
        not-yet-started tasks are replaced (plan edits / replans); tasks that
        already ran are kept for history but marked ``superseded`` from the
        second revision on, so the current plan alone drives scheduling,
        gates, and completion.
        """
        old = (
            (
                await self._session.execute(
                    select(Task).where(
                        Task.workflow_id == workflow_id,
                        Task.status.in_(NON_STARTED_STATUSES),
                    )
                )
            )
            .scalars()
            .all()
        )
        for task in old:
            await self._session.delete(task)

        if revision > 1:
            previous = (
                (
                    await self._session.execute(
                        select(Task).where(
                            Task.workflow_id == workflow_id,
                            Task.status.in_(("done", "failed")),
                        )
                    )
                )
                .scalars()
                .all()
            )
            for task in previous:
                task.status = SUPERSEDED_STATUS

        artifact = Artifact(
            workflow_id=workflow_id,
            kind="plan",
            path=path,
            summary=f"Plan v{revision}: {strategy_summary}"[:1000],
            version=revision,
            created_by_agent="project_manager",
        )
        self._session.add(artifact)
        await self._session.flush()

        workflow = await self._session.get(Workflow, workflow_id)
        if workflow is None:
            raise LookupError(f"workflow {workflow_id} disappeared mid-flight")
        workflow.plan_artifact_id = artifact.id

        tasks: list[Task] = []
        for row in task_rows:
            task = Task(
                workflow_id=workflow_id,
                title=row["title"],
                description=row["description"],
                acceptance_criteria=row["acceptance_criteria"],
                assigned_agent=row["assigned_agent"],
                depends_on=row["depends_on"],
                status="pending",
            )
            self._session.add(task)
            tasks.append(task)
        await self._session.flush()
        logger.info(
            "plan persisted",
            extra=log_extra(workflow_id=str(workflow_id), revision=revision, tasks=len(tasks)),
        )
        return tasks

    async def latest_plan_artifact(self, workflow_id: UUID) -> Artifact | None:
        result = await self._session.execute(
            select(Artifact)
            .where(Artifact.workflow_id == workflow_id, Artifact.kind == "plan")
            .order_by(Artifact.version.desc())
            .limit(1)
        )
        artifact: Artifact | None = result.scalar_one_or_none()
        return artifact

    # -- tasks ---------------------------------------------------------------

    async def list_tasks(self, workflow_id: UUID) -> list[Task]:
        result = await self._session.execute(
            select(Task)
            .where(Task.workflow_id == workflow_id)
            .order_by(Task.created_at, Task.title)
        )
        return list(result.scalars())

    async def get_task(self, task_id: UUID) -> Task | None:
        task: Task | None = await self._session.get(Task, task_id)
        return task

    async def set_task_status(self, task_id: UUID, status: str) -> None:
        task = await self.get_task(task_id)
        if task is None:
            raise LookupError(f"task {task_id} disappeared mid-flight")
        task.status = status

    async def reset_stale_running(self, workflow_id: UUID) -> int:
        """After a worker crash, tasks left ``running`` (and their agent runs)
        are stale under the workflow lock; reset them for re-dispatch.
        Returns the number of reset tasks."""
        tasks = (
            (
                await self._session.execute(
                    select(Task).where(Task.workflow_id == workflow_id, Task.status == "running")
                )
            )
            .scalars()
            .all()
        )
        for task in tasks:
            task.status = "pending"
            runs = (
                (
                    await self._session.execute(
                        select(AgentRun).where(
                            AgentRun.task_id == task.id, AgentRun.status == "running"
                        )
                    )
                )
                .scalars()
                .all()
            )
            for run in runs:
                run.status = "failed"
                run.error = "interrupted by worker restart"
                run.finished_at = datetime.now(UTC)
        if tasks:
            logger.info(
                "stale running tasks reset",
                extra=log_extra(workflow_id=str(workflow_id), count=len(tasks)),
            )
        return len(tasks)

    async def create_agent_run(self, task_id: UUID, agent: str) -> AgentRun:
        task = await self.get_task(task_id)
        if task is None:
            raise LookupError(f"task {task_id} disappeared mid-flight")
        task.status = "running"
        task.attempt += 1
        agent_run = AgentRun(
            task_id=task_id,
            agent=agent,
            status="running",
            started_at=datetime.now(UTC),
        )
        self._session.add(agent_run)
        await self._session.flush()
        return agent_run

    async def finish_agent_run(
        self,
        agent_run_id: UUID,
        *,
        success: bool,
        error: str | None = None,
        token_usage: dict[str, int] | None = None,
    ) -> None:
        agent_run = await self._session.get(AgentRun, agent_run_id)
        if agent_run is None:
            raise LookupError(f"agent run {agent_run_id} disappeared mid-flight")
        agent_run.status = "success" if success else "failed"
        agent_run.finished_at = datetime.now(UTC)
        if error:
            agent_run.error = error[:2000]
        if token_usage:
            agent_run.token_usage = token_usage
            cost = token_usage.get("cost_usd")
            if isinstance(cost, (int, float)):
                agent_run.cost_usd = float(cost)

    async def create_task_artifact(
        self,
        workflow_id: UUID,
        task_id: UUID,
        *,
        path: str,
        summary: str,
        kind: str = "report",
        created_by: str,
        version: int = 1,
    ) -> Artifact:
        """One task output artifact row (``kind`` per docs/DATA_MODEL.md) plus
        its ``role="output"`` link to the producing task.

        ``version`` is the producing task's attempt, so a re-dispatched task
        (retry or gate-driven revision) writes a new version while the previous
        attempt's artifacts stay in the database as history.
        """
        artifact = Artifact(
            workflow_id=workflow_id,
            kind=kind[:40],
            path=path,
            summary=summary[:1000],
            created_by_agent=created_by,
            version=version,
        )
        self._session.add(artifact)
        await self._session.flush()
        self._session.add(TaskArtifact(task_id=task_id, artifact_id=artifact.id, role="output"))
        return artifact

    async def output_artifacts_latest(
        self, task_ids: list[UUID]
    ) -> dict[UUID, list[Artifact]]:
        """Each task's output artifacts from its **latest attempt** only.

        Gate consumers must judge the current implementation, never a mix of
        attempts; older versions remain queryable as history (the API reads
        artifact rows directly).
        """
        if not task_ids:
            return {}
        rows = (
            await self._session.execute(
                select(TaskArtifact.task_id, Artifact)
                .join(Artifact, Artifact.id == TaskArtifact.artifact_id)
                .where(
                    TaskArtifact.role == "output",
                    TaskArtifact.task_id.in_(task_ids),
                )
                .order_by(Artifact.created_at, Artifact.id)
            )
        ).all()
        latest: dict[UUID, int] = {}
        for task_id, artifact in rows:
            latest[task_id] = max(latest.get(task_id, 0), artifact.version)
        grouped: dict[UUID, list[Artifact]] = {}
        for task_id, artifact in rows:
            if artifact.version == latest.get(task_id):
                grouped.setdefault(task_id, []).append(artifact)
        return grouped

    async def current_verdict_artifacts(
        self, workflow_id: UUID
    ) -> list[tuple[Task, Artifact]]:
        """Review/QA verdict artifacts produced by their task's current attempt.

        Comparing ``artifacts.version`` with ``tasks.attempt`` ties a verdict to
        the attempt that produced it: a re-dispatched gate task whose new
        attempt wrote no verdict yet has no entry here (the old verdict does
        not stand in for it).
        """
        rows = (
            await self._session.execute(
                select(Task, Artifact)
                .join(TaskArtifact, TaskArtifact.task_id == Task.id)
                .join(Artifact, Artifact.id == TaskArtifact.artifact_id)
                .where(
                    Task.workflow_id == workflow_id,
                    Task.assigned_agent.in_(("code_reviewer", "qa_engineer")),
                    Artifact.kind.in_(("review", "qa_report")),
                    Artifact.version == Task.attempt,
                )
                .order_by(Artifact.created_at, Artifact.id)
            )
        ).all()
        return [(task, artifact) for task, artifact in rows]

    async def successful_run_counts(self, task_ids: list[UUID]) -> dict[UUID, int]:
        """Completed implementations per task (successful agent runs)."""
        if not task_ids:
            return {}
        rows = (
            await self._session.execute(
                select(AgentRun.task_id, func.count())
                .where(
                    AgentRun.task_id.in_(task_ids),
                    AgentRun.status == "success",
                )
                .group_by(AgentRun.task_id)
            )
        ).all()
        return {task_id: int(count) for task_id, count in rows}

    async def input_artifact_summaries(self, task_id: UUID) -> list[tuple[str, str]]:
        """(label, summary) pairs for artifacts produced by this task's
        dependencies (context discipline: summaries, never full payloads).

        Only the dependencies' latest attempt is included: after a gate-driven
        revision, downstream work sees the current implementation's summaries,
        not one per historical attempt.
        """
        task = await self.get_task(task_id)
        if task is None or not task.depends_on:
            return []
        grouped = await self.output_artifacts_latest(list(task.depends_on))
        return [
            (f"artifact:{artifact.id}", artifact.summary or artifact.path)
            for dep in task.depends_on
            for artifact in grouped.get(dep, [])
        ]

    async def input_artifact_rows(self, task_id: UUID) -> list[tuple[UUID, Artifact]]:
        """``(producing_task_id, artifact)`` for this task's dependencies'
        latest attempt (in dependency order).

        The producing task id is carried alongside the artifact so consumers
        can stamp which implementation rounds they inspected (the ``artifacts``
        table itself links to tasks through ``task_artifacts``).
        """
        task = await self.get_task(task_id)
        if task is None or not task.depends_on:
            return []
        grouped = await self.output_artifacts_latest(list(task.depends_on))
        return [
            (dep, artifact) for dep in task.depends_on for artifact in grouped.get(dep, [])
        ]

    async def task_summaries_by_status(
        self, workflow_id: UUID
    ) -> dict[str, list[dict[str, Any]]]:
        """Per-task title/last-error summaries grouped by status (replan input)."""
        tasks = await self.list_tasks(workflow_id)
        errors: dict[UUID, str] = {}
        if tasks:
            runs = (
                (
                    await self._session.execute(
                        select(AgentRun)
                        .where(AgentRun.task_id.in_([t.id for t in tasks]))
                        .order_by(AgentRun.created_at)
                    )
                )
                .scalars()
                .all()
            )
            for run in runs:
                if run.error:
                    errors[run.task_id] = run.error
        grouped: dict[str, list[dict[str, Any]]] = {"done": [], "failed": [], "pending": []}
        for task in tasks:
            entry: dict[str, Any] = {
                "title": task.title,
                "agent": task.assigned_agent,
                "attempt": task.attempt,
            }
            if task.status == "done":
                grouped["done"].append(entry)
            elif task.status == "failed":
                if task.id in errors:
                    entry["error"] = errors[task.id]
                grouped["failed"].append(entry)
            else:
                grouped["pending"].append(entry)
        return grouped

    # -- approvals -----------------------------------------------------------

    async def pending_approval(self, workflow_id: UUID, action: str) -> Approval | None:
        result = await self._session.execute(
            select(Approval)
            .where(
                Approval.workflow_id == workflow_id,
                Approval.action == action,
                Approval.status == "pending",
            )
            .order_by(Approval.requested_at)
            .limit(1)
        )
        approval: Approval | None = result.scalar_one_or_none()
        return approval

    async def latest_approval_for_action(self, workflow_id: UUID, action: str) -> Approval | None:
        """Pending first, else the most recently decided one (never None while
        one exists). This is what makes gate-node re-execution on resume
        idempotent: the node re-runs ``ensure_*_approval`` before ``interrupt``
        returns the decision, and must find the SAME row, not create a new
        pending one."""
        pending = await self.pending_approval(workflow_id, action)
        if pending is not None:
            return pending
        result = await self._session.execute(
            select(Approval)
            .where(Approval.workflow_id == workflow_id, Approval.action == action)
            .order_by(Approval.decided_at.desc().nullslast(), Approval.requested_at.desc())
            .limit(1)
        )
        approval: Approval | None = result.scalar_one_or_none()
        return approval

    async def create_approval(
        self, workflow_id: UUID, *, action: str, payload_ref: str, task_id: UUID | None = None
    ) -> Approval:
        approval = Approval(
            workflow_id=workflow_id,
            task_id=task_id,
            action=action,
            payload_ref=payload_ref[:2000],
            status="pending",
        )
        self._session.add(approval)
        await self._session.flush()
        return approval

    async def get_approval(self, approval_id: UUID) -> Approval | None:
        approval: Approval | None = await self._session.get(Approval, approval_id)
        return approval

    async def list_approvals(
        self, status: str | None = None, *, owner_id: UUID | None = None
    ) -> list[Approval]:
        query = select(Approval).order_by(Approval.requested_at.desc())
        if status:
            query = query.where(Approval.status == status)
        if owner_id is not None:
            # Developer scope: approvals whose workflow belongs to their project.
            query = query.join(Workflow, Approval.workflow_id == Workflow.id).join(
                Project, Workflow.project_id == Project.id
            ).where(Project.owner_id == owner_id)
        return list((await self._session.execute(query)).scalars())

    async def latest_decided_approval(self, workflow_id: UUID) -> Approval | None:
        result = await self._session.execute(
            select(Approval)
            .where(
                Approval.workflow_id == workflow_id,
                Approval.status.in_(("approved", "rejected")),
            )
            .order_by(Approval.decided_at.desc().nullslast(), Approval.requested_at.desc())
            .limit(1)
        )
        approval: Approval | None = result.scalar_one_or_none()
        return approval

    async def decide_approval(
        self,
        approval_id: UUID,
        *,
        status: str,
        reason: str | None,
        decided_by: UUID | None = None,
    ) -> Approval:
        approval = await self.get_approval(approval_id)
        if approval is None:
            raise LookupError(f"approval {approval_id} does not exist")
        approval.status = status
        approval.decided_at = datetime.now(UTC)
        approval.reason = reason
        approval.decided_by = decided_by
        return approval

    # -- workflow outcomes ----------------------------------------------------

    async def set_workflow_status(self, workflow_id: UUID, status: str) -> None:
        await self._research.set_workflow_status(workflow_id, status)

    async def create_final_artifact(
        self, workflow_id: UUID, *, path: str, summary: str
    ) -> Artifact:
        artifact = Artifact(
            workflow_id=workflow_id,
            kind="report",
            path=path,
            summary=summary[:1000],
            created_by_agent="orchestrator",
        )
        self._session.add(artifact)
        await self._session.flush()
        return artifact

    async def fail_in_flight(self, workflow_id: UUID, error: str) -> None:
        """Mark any running tasks/agent runs failed (workflow-level failure)."""
        tasks = (
            (
                await self._session.execute(
                    select(Task).where(Task.workflow_id == workflow_id, Task.status == "running")
                )
            )
            .scalars()
            .all()
        )
        for task in tasks:
            task.status = "failed"
        runs = (
            (
                await self._session.execute(
                    select(AgentRun)
                    .join(Task, AgentRun.task_id == Task.id)
                    .where(Task.workflow_id == workflow_id, AgentRun.status == "running")
                )
            )
            .scalars()
            .all()
        )
        for run in runs:
            run.status = "failed"
            run.error = error[:2000]
            run.finished_at = datetime.now(UTC)

    async def workflow_usage(self, workflow_id: UUID) -> dict[str, int]:
        """Aggregate successful LLM usage attributed to the workflow (covers
        task agents AND planning-time Project Manager calls)."""
        calls, prompt_tokens, completion_tokens = (
            await self._session.execute(
                select(
                    func.count(LlmCall.id),
                    func.coalesce(func.sum(LlmCall.prompt_tokens), 0),
                    func.coalesce(func.sum(LlmCall.completion_tokens), 0),
                ).where(LlmCall.workflow_id == workflow_id, LlmCall.status == "success")
            )
        ).one()
        return {
            "calls": int(calls),
            "prompt_tokens": int(prompt_tokens),
            "completion_tokens": int(completion_tokens),
            "total_tokens": int(prompt_tokens) + int(completion_tokens),
        }
