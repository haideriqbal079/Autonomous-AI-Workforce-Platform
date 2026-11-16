"""Workflow lifecycle integration tests: real Postgres + Redis.

Proves the Phase 1 exit criterion end to end (without a real LLM):

* create → worker claims → runs to completion with per-node events
* a run interrupted mid-graph is resumed from the Postgres checkpoint —
  completed nodes are NOT re-executed — and finishes with the artifact
* the finished workflow refuses resume
"""

from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.agents.shared.registry import AgentRegistry, build_registry, set_override
from app.core.config import get_settings
from app.db.models import AuditLog, Project, User
from app.db.session import get_session_factory
from app.integrations import checkpoint as checkpoint_mod
from app.integrations.events import EVENT_NODE_COMPLETED, EVENT_NODE_STARTED, TERMINAL_EVENTS
from app.integrations.queue import close_queue, init_queue
from app.schemas.workflow import WorkflowCreateRequest
from app.services.workflow_runner import WorkflowRunner
from app.services.workflows import WorkflowNotResumableError, WorkflowService
from app.workers.tasks import RESEARCH_STATE_TYPES
from tests.fakes import FakeResearchGateway

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture
async def runner_env(integration_services: None):  # type: ignore[no-untyped-def]
    """Worker-side wiring: checkpointer, queue pool, registry with fake LLM."""
    await checkpoint_mod.init_checkpointer(serde=checkpoint_mod.build_serde(RESEARCH_STATE_TYPES))
    await init_queue()
    set_override(build_registry(get_settings(), FakeResearchGateway()))  # type: ignore[arg-type]
    yield
    # Swap back to a clean registry for other tests.
    set_override(AgentRegistry({}))
    await close_queue()
    await checkpoint_mod.close_checkpointer()


@pytest_asyncio.fixture
async def project_id() -> UUID:
    async with get_session_factory()() as session:
        user = User(email=f"runner-{uuid4()}@example.com", role="viewer")
        session.add(user)
        await session.flush()
        project = Project(name="Workflow demo", description=None, owner_id=user.id)
        session.add(project)
        await session.commit()
        return project.id


async def _new_workflow(project_id: UUID) -> UUID:
    created = await WorkflowService().create_workflow(
        WorkflowCreateRequest(
            project_id=project_id,
            goal="Assess the pilot program for expansion.",
            context="user-brief: the pilot met its targets",
        )
    )
    return created.workflow_id


async def _audit_events(workflow_id: UUID) -> list[tuple[str, dict[str, object]]]:
    async with get_session_factory()() as session:
        rows = (
            (
                await session.execute(
                    select(AuditLog)
                    .where(AuditLog.workflow_id == workflow_id)
                    .order_by(AuditLog.created_at, AuditLog.id)
                )
            )
            .scalars()
            .all()
        )
        return [(row.event_type, row.payload) for row in rows]


async def test_workflow_runs_to_completion_with_node_events(
    runner_env: None, project_id: UUID
) -> None:
    workflow_id = await _new_workflow(project_id)

    detail = await WorkflowService().get_workflow(workflow_id)
    assert detail.status == "planning"  # worker has not run yet
    assert detail.lock_held is False

    await WorkflowRunner(workflow_id).run()

    detail = await WorkflowService().get_workflow(workflow_id)
    assert detail.status == "completed"
    assert len(detail.tasks) == 1
    assert detail.tasks[0].status == "done"
    assert detail.agent_runs[0].status == "success"
    assert detail.usage.calls == 5
    assert detail.usage.total_tokens > 0

    events = await _audit_events(workflow_id)
    started = [e for e, _ in events if e == EVENT_NODE_STARTED]
    completed = [e for e, _ in events if e == EVENT_NODE_COMPLETED]
    assert len(started) == 5 and len(completed) == 5
    assert events[-1][0] in TERMINAL_EVENTS


async def test_killed_run_resumes_from_checkpoint_without_redoing_nodes(
    runner_env: None, project_id: UUID
) -> None:
    """First attempt crashes mid-graph (simulated kill after 2 nodes); the
    resume must continue from the Postgres checkpoint, executing only the
    remaining three nodes, and complete the workflow."""
    workflow_id = await _new_workflow(project_id)

    # Attempt 1: registry agent's gateway dies after 2 completed nodes. In
    # arq terms this is job_try=1 (not the final retry): the runner leaves
    # the workflow running so the retry can resume.
    set_override(
        build_registry(  # type: ignore[arg-type]
            get_settings(), FakeResearchGateway(fail_after=2)
        )
    )
    with pytest.raises(RuntimeError, match="simulated crash"):
        await WorkflowRunner(workflow_id).run(final_attempt=False)

    detail = await WorkflowService().get_workflow(workflow_id)
    assert detail.status == "running"

    events_after_kill = await _audit_events(workflow_id)
    completed_after_kill = [e for e, _ in events_after_kill if e == EVENT_NODE_COMPLETED]
    assert len(completed_after_kill) == 2

    # Attempt 2: healthy agent resumes from the checkpoint.
    set_override(
        build_registry(get_settings(), FakeResearchGateway())  # type: ignore[arg-type]
    )
    await WorkflowRunner(workflow_id).run()

    detail = await WorkflowService().get_workflow(workflow_id)
    assert detail.status == "completed"
    assert detail.usage.calls == 5  # 2 before the kill + 3 after (nothing redone)
    started = [e for e, _ in await _audit_events(workflow_id) if e == EVENT_NODE_STARTED]
    assert len(started) == 5  # 2 started before the kill + 3 on resume


async def test_completed_workflow_refuses_resume(runner_env: None, project_id: UUID) -> None:
    workflow_id = await _new_workflow(project_id)
    await WorkflowRunner(workflow_id).run()
    with pytest.raises(WorkflowNotResumableError):
        await WorkflowService().resume_workflow(workflow_id)
