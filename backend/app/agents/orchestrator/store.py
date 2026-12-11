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

import json
import logging
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol
from uuid import UUID

from app.agents.orchestrator.gates import GateSnapshot, GateVerdict
from app.agents.orchestrator.scheduler import TaskView, can_retry
from app.agents.project_manager.schemas import TaskPlan
from app.agents.shared.tasks import (
    TaskArtifactView,
    TaskOutcome,
    bounded_artifact_content,
)
from app.core.config import get_settings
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
from app.services.artifacts import (
    read_artifact_content,
    write_artifact_drafts,
    write_final_report_file,
    write_plan_file,
)
from app.services.emitter import WorkflowEventEmitter

logger = logging.getLogger(__name__)

PLAN_APPROVAL_ACTION = "plan_approval"
ESCALATION_APPROVAL_ACTION = "failure_escalation"


class OrchestrationStoreProtocol(Protocol):
    """What supervisor graph nodes may call (see module docstring)."""

    @property
    def workflow_id(self) -> UUID:
        """The workflow this store executes (also seeds the trace id)."""
        ...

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

    async def datasets(self) -> list[dict[str, Any]]:
        """CSV datasets attached to this workflow (id/name/storage path)."""
        ...

    async def input_artifacts(self, task_id: UUID) -> list[TaskArtifactView]:
        """Dependency outputs for this task (by reference + bounded content)."""
        ...

    async def previous_outputs(self, task_id: UUID) -> list[TaskArtifactView]:
        """This task's own latest outputs (what a revision starts from)."""
        ...

    async def gate_snapshot(self) -> GateSnapshot:
        """Current review/QA verdicts per gate task + completed implementations."""
        ...

    async def reopen_for_revision(self, task_ids: Sequence[UUID]) -> int:
        """Set tasks back to ``pending`` so they are dispatched again."""
        ...

    async def record_gate_event(
        self, event_type: str, payload: dict[str, Any]
    ) -> None:
        """Audit + publish one gate transition (revision/gate passed/blocked)."""
        ...

    async def begin_task(self, task_id: UUID, agent: str) -> UUID: ...

    async def complete_task(
        self,
        task_id: UUID,
        agent_run_id: UUID,
        *,
        agent: str,
        outcome: TaskOutcome,
        usage: dict[str, Any],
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

    async def get_resume_decision(
        self, approval_id: str | None = None
    ) -> dict[str, Any] | None:
        """Latest decided approval → ``Command(resume=...)`` value (None =
        still pending: a redelivered job must not resume the interrupt).

        ``approval_id`` (the id carried by the pending interrupt) pins the
        decision to the gate actually parked, so a stale plan decision can
        never be replayed into a later escalation interrupt.
        """
        ...


def escalation_summary(
    failed: list[dict[str, Any]], blocked_gates: Sequence[dict[str, Any]] = ()
) -> str:
    """Compact JSON summary stored on the escalation approval row (payload_ref)."""
    return json.dumps(
        {"failed_tasks": failed, "blocked_gates": list(blocked_gates)},
        ensure_ascii=False,
        default=str,
    )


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

    async def get_resume_decision(
        self, approval_id: str | None = None
    ) -> dict[str, Any] | None:
        async with get_session_factory()() as session:
            repo = OrchestrationRepository(session)
            approval = None
            if approval_id:
                try:
                    approval = await repo.get_approval(UUID(approval_id))
                except ValueError:
                    approval = None
            if approval is None:
                approval = await repo.latest_decided_approval(self._workflow_id)
        if approval is None or approval.status not in ("approved", "rejected"):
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

    async def datasets(self) -> list[dict[str, Any]]:
        from app.services.datasets import DatasetService

        return await DatasetService.for_workflow(self._workflow_id)

    async def input_artifacts(self, task_id: UUID) -> list[TaskArtifactView]:
        """Dependency outputs, by reference plus bounded inline payloads.

        Context discipline (ARCHITECTURE §4) is enforced here: every artifact is
        listed, but its payload is inlined only while the per-artifact and
        workflow-attempt caps allow it. Consumers (e.g. the Code Reviewer) must
        treat a ``None`` content as "by reference only".
        """
        async with get_session_factory()() as session:
            rows = await OrchestrationRepository(session).input_artifact_rows(task_id)
        settings = get_settings()
        views: list[TaskArtifactView] = []
        remaining = settings.context_artifacts_max_chars
        for producing_task_id, artifact in rows:
            # UTF-8 worst case is 4 bytes per char: never read past the cap.
            content = read_artifact_content(
                artifact.path, max_bytes=settings.context_artifacts_max_chars * 4
            )
            inlined = None
            if content is not None:
                inlined = bounded_artifact_content(
                    content, max_chars=min(settings.context_artifact_max_chars, remaining)
                )
            if inlined is not None:
                remaining -= len(
                    json.dumps(inlined, ensure_ascii=False, default=str)
                )
            views.append(
                {
                    "artifact_id": str(artifact.id),
                    "task_id": str(producing_task_id),
                    "name": Path(artifact.path).name,
                    "kind": artifact.kind,
                    "summary": artifact.summary or "",
                    "path": artifact.path,
                    "created_by": artifact.created_by_agent or "",
                    "version": artifact.version,
                    "content": inlined,
                }
            )
        return views

    async def previous_outputs(self, task_id: UUID) -> list[TaskArtifactView]:
        """This task's own latest outputs, bounded like dependency artifacts.

        A revision starts from exactly what was delivered last time (never from
        an earlier attempt), while the previous versions remain in the database
        as history.
        """
        async with get_session_factory()() as session:
            repo = OrchestrationRepository(session)
            task = await repo.get_task(task_id)
            if task is None:
                return []
            grouped = await repo.output_artifacts_latest([task_id])
        settings = get_settings()
        views: list[TaskArtifactView] = []
        remaining = settings.context_artifacts_max_chars
        for artifact in grouped.get(task_id, []):
            content = read_artifact_content(
                artifact.path, max_bytes=settings.context_artifacts_max_chars * 4
            )
            inlined = None
            if content is not None:
                inlined = bounded_artifact_content(
                    content,
                    max_chars=min(settings.context_artifact_max_chars, remaining),
                )
            if inlined is not None:
                remaining -= len(
                    json.dumps(inlined, ensure_ascii=False, default=str)
                )
            views.append(
                {
                    "artifact_id": str(artifact.id),
                    "task_id": str(task_id),
                    "name": Path(artifact.path).name,
                    "kind": artifact.kind,
                    "summary": artifact.summary or "",
                    "path": artifact.path,
                    "created_by": artifact.created_by_agent or "",
                    "version": artifact.version,
                    "content": inlined,
                }
            )
        return views

    async def gate_snapshot(self) -> GateSnapshot:
        """Read back the verdicts of the gate tasks' **current** attempts.

        Verdicts live in the persisted review/QA artifacts (not in the model's
        prose and not only in checkpoint state), so gate evaluation after a
        restart sees exactly what was written.
        """
        async with get_session_factory()() as session:
            repo = OrchestrationRepository(session)
            tasks = await repo.list_tasks(self._workflow_id)
            rows = await repo.current_verdict_artifacts(self._workflow_id)
            implementations = [
                task.id
                for task in tasks
                if task.assigned_agent == "software_engineer"
            ]
            runs = await repo.successful_run_counts(implementations)
        settings = get_settings()
        verdicts: dict[UUID, GateVerdict] = {}
        for task, artifact in rows:
            content = read_artifact_content(
                artifact.path, max_bytes=settings.context_artifacts_max_chars * 4
            )
            report = content if isinstance(content, dict) else {}
            raw_verdict = report.get("verdict")
            verdicts[task.id] = GateVerdict(
                task_id=task.id,
                agent=task.assigned_agent,
                attempt=task.attempt,
                status=task.status,
                verdict=raw_verdict if isinstance(raw_verdict, str) else None,
                summary=(artifact.summary or str(report.get("summary") or ""))[:1000],
                report=bounded_artifact_content(
                    report, max_chars=settings.context_artifact_max_chars
                )
                or {},
            )
        return GateSnapshot(
            verdicts=tuple(verdicts.values()),
            implementation_attempts={
                str(task_id): count for task_id, count in runs.items()
            },
        )

    async def reopen_for_revision(self, task_ids: Sequence[UUID]) -> int:
        """Return tasks to ``pending`` so the next wave dispatches them again.

        Not a failure: the attempt counter (and the agent-run history) is kept,
        so the new attempt's artifacts get a new version and the old review/QA
        reports stay readable.
        """
        async with get_session_factory()() as session:
            repo = OrchestrationRepository(session)
            reopened = 0
            for task_id in task_ids:
                task = await repo.get_task(task_id)
                if task is None or task.status == "pending":
                    continue
                await repo.set_task_status(task_id, "pending")
                reopened += 1
            await session.commit()
        if reopened:
            logger.info(
                "tasks reopened for revision",
                extra=log_extra(
                    workflow_id=str(self._workflow_id), reopened=reopened
                ),
            )
        return reopened

    async def record_gate_event(
        self, event_type: str, payload: dict[str, Any]
    ) -> None:
        async with get_session_factory()() as session:
            repo = OrchestrationRepository(session)
            audit = await repo.append_audit(
                self._workflow_id, "orchestrator", event_type, payload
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
        outcome: TaskOutcome,
        usage: dict[str, Any],
    ) -> None:
        """Persist a successful attempt: agent run, task → done, one artifact
        row per outcome draft (files written by reference), completion event."""
        async with get_session_factory()() as session:
            repo = OrchestrationRepository(session)
            await repo.finish_agent_run(agent_run_id, success=True, token_usage=usage)
            task = await repo.get_task(task_id)
            if task is None:
                raise LookupError(f"task {task_id} disappeared mid-flight")
            await repo.set_task_status(task_id, "done")
            artifact_paths = write_artifact_drafts(agent_run_id, outcome.artifacts)
            artifact_ids: list[UUID] = []
            for draft, artifact_path in zip(
                outcome.artifacts, artifact_paths, strict=True
            ):
                artifact = await repo.create_task_artifact(
                    self._workflow_id,
                    task_id,
                    path=artifact_path,
                    summary=draft.summary or outcome.summary,
                    kind=draft.kind,
                    created_by=agent,
                    # Version = producing attempt: a retry or gate-driven revision
                    # writes a new version while older attempts stay as history.
                    version=task.attempt,
                )
                artifact_ids.append(artifact.id)
            # WS compatibility: the event keeps a single artifact_id — the
            # first output (the Research Analyst's report in Phase 1/2).
            payload: dict[str, Any] = {"task_id": str(task_id)}
            if artifact_ids:
                payload["artifact_id"] = str(artifact_ids[0])
            audit = await repo.append_audit(
                self._workflow_id, agent, EVENT_TASK_COMPLETED, payload
            )
            await session.commit()
        await publish_event(
            get_redis(),
            self._workflow_id,
            EVENT_TASK_COMPLETED,
            payload,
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
        artifact + terminal event (docs/ARCHITECTURE.md: never silently).

        Idempotent: the graph fails the workflow at the escalation gate and the
        runner's settle step reasserts it, so a second call must not duplicate
        the failure artifact or audit event."""
        async with get_session_factory()() as session:
            repo = OrchestrationRepository(session)
            workflow = await repo.get_workflow(self._workflow_id)
            if workflow is not None and workflow.status == "failed":
                return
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
