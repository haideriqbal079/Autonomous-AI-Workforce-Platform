"""Approval state machine + resume handoff to the worker.

Transitions: ``pending → approved | rejected`` (one-way; deciding a
non-pending approval is rejected by the service, not the DB). Approving a
plan optionally applies a user-edited plan first: it is validated with the
PM's semantic rules, persisted as a new plan artifact revision and its task
rows replace the not-yet-started ones. Any decision enqueues the worker
resume, which drives the graph with ``Command(resume=decision)``.
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from app.agents.orchestrator.store import OrchestrationStore
from app.agents.project_manager.schemas import TaskPlan
from app.agents.shared.errors import AgentOutputError
from app.agents.shared.validation import validate_task_plan
from app.core.logging import log_extra
from app.core.permissions import Principal, can_access_owned
from app.db.models import APPROVAL_STATUSES
from app.db.repositories.orchestration import OrchestrationRepository
from app.db.repositories.projects import ProjectRepository
from app.db.session import get_session_factory
from app.integrations.events import EVENT_APPROVAL_DECIDED, publish_event
from app.integrations.queue import get_queue
from app.integrations.redis import get_redis
from app.schemas.approval import ApprovalDecisionRequest, ApprovalDecisionResponse
from app.services.emitter import WorkflowEventEmitter
from app.services.workflows import WorkflowNotFoundError, WorkflowService

logger = logging.getLogger(__name__)


class ApprovalNotFoundError(Exception):
    pass


class ApprovalNotPendingError(Exception):
    """The approval was already decided (idempotency guard, not silent)."""


class WorkflowNotWaitingError(Exception):
    """The workflow is not waiting on this approval (stale decision)."""


class ApprovalService:
    async def list_approvals(
        self, status: str | None = None, *, principal: Principal | None = None
    ) -> list[Any]:
        if status is not None and status not in APPROVAL_STATUSES:
            raise ValueError(f"invalid status filter {status!r}")
        owner_id = None
        if principal is not None and not principal.sees_whole_workspace:
            owner_id = principal.id
        async with get_session_factory()() as session:
            return await OrchestrationRepository(session).list_approvals(
                status, owner_id=owner_id
            )

    async def decide(
        self,
        approval_id: UUID,
        data: ApprovalDecisionRequest,
        *,
        principal: Principal | None = None,
    ) -> ApprovalDecisionResponse:
        factory = get_session_factory()
        plan_revision: int | None = None
        actor = "user" if principal is None else f"user:{principal.id}"
        async with factory() as session:
            repo = OrchestrationRepository(session)
            approval = await repo.get_approval(approval_id)
            if approval is None:
                raise ApprovalNotFoundError(f"approval {approval_id} not found")
            if approval.status != "pending":
                raise ApprovalNotPendingError(
                    f"approval {approval_id} is already {approval.status}"
                )
            workflow = await repo.get_workflow(approval.workflow_id)
            if workflow is None:
                raise WorkflowNotFoundError(f"workflow {approval.workflow_id} not found")
            # Defense in depth: even a caller holding approvals:decide must be
            # able to see the underlying workflow (developers are own-scope).
            project = await ProjectRepository(session).get(workflow.project_id)
            if principal is not None and not can_access_owned(
                principal, project.owner_id if project else None
            ):
                raise ApprovalNotFoundError(f"approval {approval_id} not found")
            if workflow.status != "waiting_approval":
                raise WorkflowNotWaitingError(
                    f"workflow {workflow.id} is {workflow.status}, not waiting for approval"
                )

            plan: TaskPlan | None = None
            if data.edited_plan is not None:
                if approval.action != "plan_approval":
                    raise ApprovalNotPendingError(
                        "only plan approvals accept an edited plan"
                    )
                plan = self._validate_edited_plan(data.edited_plan)

            await repo.decide_approval(
                approval_id,
                status=data.decision,
                reason=data.reason,
                decided_by=principal.id if principal is not None else None,
            )
            audit = await repo.append_audit(
                workflow.id,
                actor,
                EVENT_APPROVAL_DECIDED,
                {
                    "approval_id": str(approval_id),
                    "action": approval.action,
                    "decision": data.decision,
                    "reason": data.reason[:500],
                    "plan_edited": plan is not None,
                },
            )
            await session.commit()

        if plan is not None:
            store = OrchestrationStore(workflow.id, WorkflowEventEmitter(workflow.id))
            plan_revision = await store.persist_plan(plan)

        await publish_event(
            get_redis(),
            workflow.id,
            EVENT_APPROVAL_DECIDED,
            {
                "approval_id": str(approval_id),
                "action": approval.action,
                "decision": data.decision,
            },
            audit_id=audit.id,
            created_at=audit.created_at.isoformat(),
        )

        # Any decision releases the interrupt: the worker resumes the graph
        # and applies approve/reject semantics per gate node.
        await get_queue().enqueue_job("resume_workflow", str(workflow.id))
        logger.info(
            "approval decided",
            extra=log_extra(
                workflow_id=str(workflow.id),
                approval_id=str(approval_id),
                decision=data.decision,
            ),
        )
        detail = await WorkflowService().get_workflow(workflow.id)
        return ApprovalDecisionResponse(
            approval_id=approval_id,
            status=data.decision,
            workflow_id=workflow.id,
            workflow_status=detail.status,
            plan_revision=plan_revision,
        )

    @staticmethod
    def _validate_edited_plan(payload: dict[str, Any]) -> TaskPlan:
        """Parse + semantically validate a user-edited plan (same authority
        as the PM's own output)."""
        try:
            plan = TaskPlan.model_validate(payload)
        except Exception as exc:
            raise AgentOutputError("plan", f"edited plan is not a valid TaskPlan: {exc}") from exc
        errors = validate_task_plan(plan)
        if errors:
            raise AgentOutputError("plan", f"edited plan failed semantic validation: {errors}")
        return plan
