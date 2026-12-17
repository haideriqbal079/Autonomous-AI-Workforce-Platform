"""Workflow lifecycle service: create → run → events → completed.

The API process only creates rows and enqueues worker jobs; execution lives in
``services/workflow_runner.py`` (worker process). Event delivery is the
WebSocket in ``api/workflows.py``, which replays audit rows and forwards the
Redis channel.
"""

from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import log_extra
from app.core.permissions import Principal, can_access_owned
from app.core.tracing import trace_id_for_workflow
from app.db.models import Workflow
from app.db.repositories.projects import ProjectRepository
from app.db.repositories.research import ResearchRunRepository
from app.db.session import get_session_factory
from app.integrations import locks
from app.integrations.queue import get_queue
from app.integrations.redis import get_redis
from app.schemas.dataset import DatasetRead
from app.schemas.research import LlmUsage
from app.schemas.workflow import (
    AgentRunRead,
    ArtifactContentResponse,
    ArtifactRead,
    PlanRead,
    TaskRead,
    WorkflowCreatedResponse,
    WorkflowCreateRequest,
    WorkflowDetailResponse,
    WorkflowListResponse,
    WorkflowSummaryRead,
)
from app.services.artifacts import read_artifact_content
from app.services.datasets import DatasetService

logger = logging.getLogger(__name__)


class WorkflowNotFoundError(Exception):
    """The workflow does not exist."""


class ProjectNotFoundError(Exception):
    """The referenced project does not exist."""


class WorkflowNotResumableError(Exception):
    """Resume requested for a finished workflow or while a worker holds the lock."""


class ArtifactNotFoundError(Exception):
    """The artifact does not exist for this workflow."""


class ArtifactUnreadableError(Exception):
    """The artifact exists but its payload cannot be served (missing/oversized)."""


class WorkflowService:
    async def list_workflows(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        project_id: UUID | None = None,
        principal: Principal | None = None,
    ) -> WorkflowListResponse:
        """List workflows visible to this caller, newest first."""
        owner_id = None
        if principal is not None and not principal.sees_whole_workspace:
            owner_id = principal.id
        async with get_session_factory()() as session:
            items, total = await ResearchRunRepository(session).list_workflows(
                limit=limit,
                offset=offset,
                owner_id=owner_id,
                project_id=project_id,
            )
        return WorkflowListResponse(
            items=[WorkflowSummaryRead.model_validate(item) for item in items],
            total=total,
        )

    async def create_workflow(
        self, data: WorkflowCreateRequest, *, principal: Principal | None = None
    ) -> WorkflowCreatedResponse:
        """Create the workflow row (``planning``: the Project Manager owns the
        first step — tasks come from its validated plan) and enqueue the
        worker job. Returns before any agent work has happened."""
        factory = get_session_factory()
        async with factory() as session:
            project = await ProjectRepository(session).get(data.project_id)
            # Unauthorized projects are indistinguishable from missing ones.
            if project is None or not can_access_owned(principal, project.owner_id):
                raise ProjectNotFoundError(f"project {data.project_id} not found")
            repo = ResearchRunRepository(session)
            budget = {"max_tokens": get_settings().workflow_max_total_tokens}
            # Validate attachments before creating anything: a rejected dataset
            # must not leave a half-created workflow behind. The rows are
            # attached inside the same transaction (one workflow per dataset).
            datasets = await DatasetService.validate_for_workflow(
                session, project.id, data.dataset_ids
            )
            workflow = await repo.create_workflow(
                project.id,
                data.goal,
                status="planning",
                inputs={"question": data.goal, "context": data.context},
                budget=budget,
            )
            if datasets:
                await DatasetService.attach(session, datasets, workflow.id)
                await repo.append_audit(
                    workflow.id,
                    _actor(principal),
                    "datasets_attached",
                    {
                        "dataset_ids": [str(dataset.id) for dataset in datasets],
                        "names": [dataset.name for dataset in datasets],
                    },
                )
            await repo.append_audit(
                workflow.id,
                _actor(principal),
                "workflow_created",
                {"budget": budget, "project_id": str(project.id)},
            )
            await session.commit()
            workflow_id = workflow.id

        await get_queue().enqueue_job("run_workflow", str(workflow_id))
        logger.info(
            "workflow created and queued",
            extra=log_extra(
                workflow_id=str(workflow_id),
                project_id=str(data.project_id),
                actor=_actor(principal),
            ),
        )
        return WorkflowCreatedResponse(workflow_id=workflow_id, status="planning")

    async def get_workflow(
        self, workflow_id: UUID, *, principal: Principal | None = None
    ) -> WorkflowDetailResponse:
        async with get_session_factory()() as session:
            detail = await ResearchRunRepository(session).get_workflow_detail(workflow_id)
            if detail is None:
                raise WorkflowNotFoundError(f"workflow {workflow_id} not found")
            workflow: Workflow = detail["workflow"]
            if not await can_access_workflow(session, workflow, principal):
                raise WorkflowNotFoundError(f"workflow {workflow_id} not found")
            usage = detail["usage"]
            plan_artifact = detail["plan_artifact"]
        return WorkflowDetailResponse(
            id=workflow.id,
            project_id=workflow.project_id,
            goal=workflow.goal,
            status=workflow.status,
            tasks=[TaskRead.model_validate(t, from_attributes=True) for t in detail["tasks"]],
            plan=(
                PlanRead(
                    revision=plan_artifact.version,
                    path=plan_artifact.path,
                    summary=plan_artifact.summary,
                )
                if plan_artifact
                else None
            ),
            agent_runs=[
                AgentRunRead.model_validate(r, from_attributes=True) for r in detail["agent_runs"]
            ],
            artifacts=[
                ArtifactRead.model_validate(a, from_attributes=True) for a in detail["artifacts"]
            ],
            datasets=[
                DatasetRead.model_validate(d, from_attributes=True) for d in detail["datasets"]
            ],
            usage=LlmUsage(**usage),
            trace_id=trace_id_for_workflow(workflow.id),
            lock_held=await self._lock_held(workflow_id),
        )

    async def get_artifact_content(
        self, workflow_id: UUID, artifact_id: UUID, *, principal: Principal | None = None
    ) -> ArtifactContentResponse:
        """Serve one artifact's JSON payload to the UI (charts, reports, code).

        The payload is bounded by ``artifact_content_max_bytes``; oversized or
        unreadable files are a 409-style "by reference only" state instead of
        being streamed into the browser. Ownership is checked on the workflow.
        """
        async with get_session_factory()() as session:
            repo = ResearchRunRepository(session)
            workflow = await repo.get_workflow(workflow_id)
            if workflow is None or not await can_access_workflow(session, workflow, principal):
                raise WorkflowNotFoundError(f"workflow {workflow_id} not found")
            artifact = await repo.get_artifact(workflow_id, artifact_id)
            if artifact is None:
                raise ArtifactNotFoundError("artifact not found for this workflow")
            path = artifact.path
            max_bytes = get_settings().artifact_content_max_bytes
        content = read_artifact_content(path, max_bytes=max_bytes)
        if content is None:
            raise ArtifactUnreadableError(
                "artifact content is unavailable or exceeds the display limit"
            )
        return ArtifactContentResponse(
            id=artifact.id,
            kind=artifact.kind,
            path=artifact.path,
            summary=artifact.summary,
            created_by_agent=artifact.created_by_agent,
            version=artifact.version,
            content=content,
        )

    async def resume_workflow(
        self, workflow_id: UUID, *, principal: Principal | None = None
    ) -> WorkflowDetailResponse:
        """Re-enqueue a workflow that died mid-run. Refuses finished workflows
        and workflows whose lock is still held by a live worker."""
        factory = get_session_factory()
        async with factory() as session:
            repo = ResearchRunRepository(session)
            workflow = await repo.get_workflow(workflow_id)
            if workflow is None or not await can_access_workflow(session, workflow, principal):
                raise WorkflowNotFoundError(f"workflow {workflow_id} not found")
            if workflow.status in ("completed", "cancelled"):
                raise WorkflowNotResumableError(
                    f"workflow {workflow_id} is {workflow.status} and cannot be resumed"
                )
            lock_held = await self._lock_held(workflow_id)
            if lock_held:
                raise WorkflowNotResumableError(
                    "a worker still holds the lock; wait for it to expire"
                )
            await repo.append_audit(
                workflow_id, _actor(principal), "workflow_resume_requested", {}
            )
            await session.commit()

        await get_queue().enqueue_job("resume_workflow", str(workflow_id))
        logger.info(
            "workflow resume queued",
            extra=log_extra(workflow_id=str(workflow_id), actor=_actor(principal)),
        )
        return await self.get_workflow(workflow_id, principal=principal)

    @staticmethod
    async def _lock_held(workflow_id: UUID) -> bool:
        # No token here — we only probe existence (exists() can't fake a CAS).
        return bool(await get_redis().exists(locks.workflow_lock_key(workflow_id)))

    async def assert_workflow_access(
        self, workflow_id: UUID, *, principal: Principal | None = None
    ) -> None:
        """Raise ``WorkflowNotFoundError`` unless the caller may read this workflow."""
        async with get_session_factory()() as session:
            workflow = await ResearchRunRepository(session).get_workflow(workflow_id)
            if workflow is None or not await can_access_workflow(session, workflow, principal):
                raise WorkflowNotFoundError(f"workflow {workflow_id} not found")


def _actor(principal: Principal | None) -> str:
    return "user" if principal is None else f"user:{principal.id}"


async def can_access_workflow(
    session: AsyncSession, workflow: Workflow, principal: Principal | None
) -> bool:
    if principal is None or principal.sees_whole_workspace:
        return True
    project = await ProjectRepository(session).get(workflow.project_id)
    return project is not None and can_access_owned(principal, project.owner_id)
