"""Orchestration store: the DB facade the supervisor graph nodes run through.

Graph nodes stay free of session plumbing: they call this store, which wraps
``OrchestrationRepository`` transactions and emits workflow events. Interrupt-
carrying nodes (plan/escalation gates) re-execute on resume, so every
mutating method here is idempotent — keyed on plan revision / pending
approval existence — and the audit + status side effects fire only on first
application.

``OrchestrationStoreProtocol`` is the seam the graph (and graph tests) code
against; the Postgres-backed ``OrchestrationStore`` is the production
implementation (tests/fakes.py has the in-memory double).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID

from app.agents.orchestrator.scheduler import TaskView, can_retry
from app.agents.project_manager.schemas import TaskPlan
from app.agents.research_analyst.schemas import ResearchReport
from app.core.logging import log_extra
from app.db.repositories.orchestration import OrchestrationRepository
from app.db.session import get_session_factory
from app.integrations.events import (
    EVENT_PLAN_CREATED,
    EVENT_TASK_COMPLETED,
    EVENT_TASK_FAILED,
    EVENT_TASK_STARTED,
    publish_event,
)
from app.integrations.redis import get_redis
from app.services.artifacts import write_final_report_file, write_plan_file
from app.services.emitter import WorkflowEventEmitter

logger = logging.getLogger(__name__)

PLAN_APPROVAL_ACTION = "plan_approval"
ESCALATION_APPROVAL_ACTION = "failure_escalation"


class OrchestrationStoreProtocol(Protocol):
    """What supervisor graph nodes may call (see module docstring)."""

    async def persist_plan(self, plan: TaskPlan) -> int:
        """Persist the plan (idempotent per revision); returns its revision."""
        ...

    async def ensure_plan_approval(self) -> UUID:
        """Idempotently create the pending plan approval; workflow → waiting."""
        ...

    async def ensure_escalation_approval(self, failed_summary: str) -> UUID:
        """Idempotently create the pending escalation approval."""
        ...

    async def reset_stale_running(self) -> int: ...

    async def load_tasks(self) -> list[TaskView]: ...

    async def input_summaries(self, task_id: UUID) -> list[tuple[str, str]]: ...

    async def begin_task(self, task_id: UUID, agent: str) -> UUID: ...

    async def complete_task(
        self,
        task_id: UUID,
        agent_run_id: UUID,
        *,
        agent: str,
        report: ResearchReport,
        artifact_path: str,
        usage: dict[str, int],
    ) -> None: ...

    async def fail_task(
        self, task_id: UUID, agent_run_id: UUID, *, agent: str, error: str
    ) -> str:
        """Record a failed attempt; returns "retrying" or "failed" (terminal)."""
        ...

    async def task_summaries(self) -> dict[str, list[dict[str, Any]]]: ...

    async def workflow_usage(self) -> dict[str, int]: ...

    async def write_final_report(self, report: dict[str, Any], *, summary: str) -> str: ...

    async def mark_running(self) -> None:
        """Workflow is executing again (resume from a decided gate)."""
        ...

    async def mark_completed(self) -> None: ...

    async def mark_cancelled(self, reason: str) -> None: ...

    async def mark_failed(self, error: str) -> None: ...

    async def get_resume_decision(self) -> dict[str, Any] | None:
        """Latest decided approval → ``Command(resume=...)`` value (None =
        still pending: a redelivered job must not resume the interrupt)."""
        ...


def escalation_summary(failed: list[dict[str, Any]]) -> str:
    """Compact JSON summary stored on the escalation approval row (payload_ref)."""
    import json

    return json.dumps({"failed_tasks": failed}, ensure_ascii=False, default=str)


class OrchestrationStore:
    """Production implementation over Postgres + the workflow emitter."""

    def __init__(self, workflow_id: UUID, emitter: WorkflowEventEmitter) -> None:
        self._workflow_id = workflow_id
        self._emitter = emitter

    @property
    def workflow_id(self) -> UUID:
        return self._workflow_id

    # -- planning ---------------------------------------------------------------

    async def persist_plan(self, plan: TaskPlan) -> int:
        """Write plan artifact (next version) + task projection in one tx.

        Idempotent per revision: a re-executed node (crash between commit and
        checkpoint) finds the artifact version already present and skips.
        """
        async with get_session_factory()() as session:
            repo = OrchestrationRepository(session)
            latest = await repo.latest_plan_artifact(self._workflow_id)
            revision = (latest.version if latest else 0) + 1
            if await repo.plan_artifact_version_exists(self._workflow_id, revision):
                return revision
            path = write_plan_file(self._workflow_id, plan, revision)
            # Key → UUID resolution: rows are created without dependencies,
            # then linked once every row has an id.
            created = await repo.persist_plan(
                self._workflow_id,
                revision=revision,
                path=path,
                strategy_summary=plan.strategy,
                task_rows=[
                    {
                        "title": task.title,
                        "description": task.description,
                        "acceptance_criteria": task.acceptance_criteria,
                        "assigned_agent": task.assigned_agent,
                        "depends_on": [],
                    }
                    for task in plan.tasks
                ],
            )
            key_to_id = {task.key: created[i].id for i, task in enumerate(plan.tasks)}
            for task, row in zip(plan.tasks, created, strict=True):
                row.depends_on = [key_to_id[dep] for dep in task.depends_on]
            audit = await repo.append_audit(
                self._workflow_id,
                "project_manager",
                EVENT_PLAN_CREATED,
                {
                    "revision": revision,
                    "tasks": [
                        {"key": task.key, "title": task.title, "agent": task.assigned_agent}
                        for task in plan.tasks
                    ],
                },
            )
            await session.commit()
        await publish_event(
            get_redis(),
            self._workflow_id,
            EVENT_PLAN_CREATED,
            {"revision": revision},
            audit_id=audit.id,
            created_at=audit.created_at.isoformat(),
        )
        return revision

    async def _ensure_approval(
        self, action: str, payload_ref: str, waiting_status: bool = True
    ) -> UUID:
        """Idempotently ensure the action's approval (create + waiting status
        + audit ONLY on first creation); returns the row's id either way."""
        async with get_session_factory()() as session:
            repo = OrchestrationRepository(session)
            approval = await repo.latest_approval_for_action(self._workflow_id, action)
            if approval is not None:
                await session.commit()
                return approval.id
            approval = await repo.create_approval(
                self._workflow_id, action=action, payload_ref=payload_ref
            )
            if waiting_status:
                await repo.set_workflow_status(self._workflow_id, "waiting_approval")
            payload = {
                "approval_id": str(approval.id),
                "action": action,
                "payload_ref": payload_ref,
            }
            audit = await repo.append_audit(
                self._workflow_id, "orchestrator", "approval_requested", payload
            )
            await session.commit()
        await self._emitter.publish_audit("approval_requested", payload, audit)
        return approval.id

    async def ensure_plan_approval(self) -> UUID:
        artifact = await self._latest_plan_path()
        return await self._ensure_approval(PLAN_APPROVAL_ACTION, artifact)

    async def ensure_escalation_approval(self, failed_summary: str) -> UUID:
        return await self._ensure_approval(ESCALATION_APPROVAL_ACTION, failed_summary)

    async def _latest_plan_path(self) -> str:
        async with get_session_factory()() as session:
            artifact = await OrchestrationRepository(session).latest_plan_artifact(
                self._workflow_id
            )
        return artifact.path if artifact else ""

    async def get_resume_decision(self) -> dict[str, Any] | None:
        async with get_session_factory()() as session:
            approval = await OrchestrationRepository(session).latest_decided_approval(
                self._workflow_id
            )
        if approval is None:
            return None
        return {
            "approval_id": str(approval.id),
            "action": approval.action,
            "decision": approval.status,  # approved | rejected
            "reason": approval.reason,
        }

    # -- execution ----------------------------------------------------------------

    async def reset_stale_running(self) -> int:
        async with get_session_factory()() as session:
            reset = await OrchestrationRepository(session).reset_stale_running(
                self._workflow_id
            )
            await session.commit()
        return reset

    async def load_tasks(self) -> list[TaskView]:
        async with get_session_factory()() as session:
            tasks = await OrchestrationRepository(session).list_tasks(self._workflow_id)
        return [
            TaskView(
                id=task.id,
                title=task.title,
                description=task.description or "",
                acceptance_criteria=list(task.acceptance_criteria),
                assigned_agent=task.assigned_agent,
                status=task.status,
                depends_on=list(task.depends_on),
                attempt=task.attempt,
                max_retries=task.max_retries,
            )
            for task in tasks
        ]

    async def input_summaries(self, task_id: UUID) -> list[tuple[str, str]]:
        async with get_session_factory()() as session:
            return await OrchestrationRepository(session).input_artifact_summaries(task_id)

    async def begin_task(self, task_id: UUID, agent: str) -> UUID:
        async with get_session_factory()() as session:
            repo = OrchestrationRepository(session)
            agent_run = await repo.create_agent_run(task_id, agent)
            audit = await repo.append_audit(
                self._workflow_id,
                agent,
                EVENT_TASK_STARTED,
                {"task_id": str(task_id), "agent": agent},
            )
            await session.commit()
        await publish_event(
            get_redis(),
            self._workflow_id,
            EVENT_TASK_STARTED,
            {"task_id": str(task_id), "agent": agent},
            audit_id=audit.id,
            created_at=audit.created_at.isoformat(),
        )
        return agent_run.id

    async def complete_task(
        self,
        task_id: UUID,
        agent_run_id: UUID,
        *,
        agent: str,
        report: ResearchReport,
        artifact_path: str,
        usage: dict[str, int],
    ) -> None:
        async with get_session_factory()() as session:
            repo = OrchestrationRepository(session)
            await repo.finish_agent_run(agent_run_id, success=True, token_usage=usage)
            await repo.set_task_status(task_id, "done")
            artifact = await repo.create_report_artifact(
                self._workflow_id,
                task_id,
                path=artifact_path,
                summary=report.summary,
                created_by=agent,
            )
            audit = await repo.append_audit(
                self._workflow_id,
                agent,
                EVENT_TASK_COMPLETED,
                {"task_id": str(task_id), "artifact_id": str(artifact.id)},
            )
            await session.commit()
        await publish_event(
            get_redis(),
            self._workflow_id,
            EVENT_TASK_COMPLETED,
            {"task_id": str(task_id), "artifact_id": str(artifact.id)},
            audit_id=audit.id,
            created_at=audit.created_at.isoformat(),
        )

    async def fail_task(
        self, task_id: UUID, agent_run_id: UUID, *, agent: str, error: str
    ) -> str:
        async with get_session_factory()() as session:
            repo = OrchestrationRepository(session)
            await repo.finish_agent_run(agent_run_id, success=False, error=error)
            task = await repo.get_task(task_id)
            if task is None:
                raise LookupError(f"task {task_id} disappeared mid-flight")
            retryable = can_retry(
                TaskView(
                    id=task.id,
                    title=task.title,
                    description=task.description or "",
                    attempt=task.attempt,
                    max_retries=task.max_retries,
                )
            )
            task.status = "pending" if retryable else "failed"
            payload = {
                "task_id": str(task_id),
                "attempt": task.attempt,
                "retrying": retryable,
                "error": error[:500],
            }
            audit = await repo.append_audit(
                self._workflow_id, agent, EVENT_TASK_FAILED, payload
            )
            await session.commit()
        await publish_event(
            get_redis(),
            self._workflow_id,
            EVENT_TASK_FAILED,
            payload,
            audit_id=audit.id,
            created_at=audit.created_at.isoformat(),
        )
        return "retrying" if retryable else "failed"

    async def task_summaries(self) -> dict[str, list[dict[str, Any]]]:
        async with get_session_factory()() as session:
            return await OrchestrationRepository(session).task_summaries_by_status(
                self._workflow_id
            )

    async def workflow_usage(self) -> dict[str, int]:
        async with get_session_factory()() as session:
            return await OrchestrationRepository(session).workflow_usage(self._workflow_id)

    # -- outcomes -------------------------------------------------------------------

    async def mark_running(self) -> None:
        async with get_session_factory()() as session:
            repo = OrchestrationRepository(session)
            await repo.set_workflow_status(self._workflow_id, "running")
            await session.commit()

    async def write_final_report(self, report: dict[str, Any], *, summary: str) -> str:
        path = write_final_report_file(self._workflow_id, report)
        async with get_session_factory()() as session:
            repo = OrchestrationRepository(session)
            await repo.create_final_artifact(self._workflow_id, path=path, summary=summary)
            await session.commit()
        return path

    async def mark_completed(self) -> None:
        async with get_session_factory()() as session:
            repo = OrchestrationRepository(session)
            await repo.set_workflow_status(self._workflow_id, "completed")
            audit = await repo.append_audit(
                self._workflow_id, "orchestrator", "research_completed", {}
            )
            await session.commit()
        await self._emitter.publish_audit("research_completed", {}, audit)
        logger.info("workflow completed", extra=log_extra(workflow_id=str(self._workflow_id)))

    async def mark_cancelled(self, reason: str) -> None:
        async with get_session_factory()() as session:
            repo = OrchestrationRepository(session)
            await repo.fail_in_flight(self._workflow_id, reason)
            await repo.set_workflow_status(self._workflow_id, "cancelled")
            audit = await repo.append_audit(
                self._workflow_id,
                "orchestrator",
                "workflow_cancelled",
                {"reason": reason[:500]},
            )
            await session.commit()
        await self._emitter.publish_audit(
            "workflow_cancelled", {"reason": reason[:500]}, audit
        )

    async def mark_failed(self, error: str) -> None:
        """Workflow-level failure: in-flight rows failed + failure report
        artifact + terminal event (docs/ARCHITECTURE.md: never silently)."""
        async with get_session_factory()() as session:
            repo = OrchestrationRepository(session)
            await repo.fail_in_flight(self._workflow_id, error)
            usage = await repo.workflow_usage(self._workflow_id)
            await repo.set_workflow_status(self._workflow_id, "failed")
            path = write_final_report_file(
                self._workflow_id,
                {
                    "status": "failed",
                    "error": error[:2000],
                    "usage": usage,
                    "finished_at": datetime.now(UTC).isoformat(),
                },
            )
            await repo.create_final_artifact(
                self._workflow_id,
                path=path,
                summary=f"Workflow failed: {error}"[:1000],
            )
            audit = await repo.append_audit(
                self._workflow_id,
                "orchestrator",
                "research_failed",
                {"error": error[:2000], "usage": usage},
            )
            await session.commit()
        await self._emitter.publish_audit(
            "research_failed", {"error": error[:2000], "usage": usage}, audit
        )
        logger.warning(
            "workflow failed",
            extra=log_extra(workflow_id=str(self._workflow_id), error=error[:200]),
        )
