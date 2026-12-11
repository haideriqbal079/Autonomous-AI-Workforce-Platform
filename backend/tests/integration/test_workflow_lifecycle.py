"""Workflow lifecycle integration tests: real Postgres + Redis.

Proves the Phase 2 exit criteria end to end (without a real LLM):

* create → worker plans → the DAG is persisted and parked on the plan
  approval gate (``waiting_approval``); a redelivered job stays parked
* the human decision (approvals service) releases the interrupt; the worker
  resumes from the checkpoint, runs the task DAG in dependency order and
  aggregates a final report — tasks/artifacts/usage all attributable
* rejecting the plan cancels the workflow without executing tasks
* repeated specialist failures exhaust bounded retries + replans and park on
  the failure-escalation gate; the human's decision finishes or fails the run
"""

from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from sqlalchemy import func, select

from app.agents.project_manager.agent import ProjectManagerAgent
from app.agents.research_analyst.agent import ResearchAnalystAgent
from app.agents.shared.registry import AgentRegistry, clear_override, set_override
from app.db.models import Approval, AuditLog, LlmCall, Project, User
from app.db.session import get_session_factory
from app.integrations import checkpoint as checkpoint_mod
from app.integrations.events import (
    EVENT_NODE_STARTED,
    EVENT_TASK_FAILED,
    EVENT_TASK_STARTED,
    EVENT_WORKFLOW_COMPLETED,
    TERMINAL_EVENTS,
)
from app.integrations.queue import close_queue, init_queue
from app.schemas.approval import ApprovalDecisionRequest
from app.schemas.workflow import WorkflowCreateRequest
from app.services.approvals import ApprovalService
from app.services.workflow_runner import WorkflowRunner
from app.services.workflows import WorkflowNotResumableError, WorkflowService
from app.workers.tasks import ORCHESTRATOR_STATE_TYPES
from tests.fakes import (
    FakePlanningGateway,
    FakeResearchGateway,
    dependent_plan_payload,
    research_responses,
    valid_plan_payload,
)

pytestmark = pytest.mark.integration

PM_PLAN_PROMPT_MARKER = "Node: plan"


def _registry(
    *,
    pm_gateway: FakePlanningGateway | None = None,
    research_gateway: FakeResearchGateway | None = None,
) -> AgentRegistry:
    # The default plan is DEPENDENT (scan-b → scan-a) so the tests prove
    # dependency persistence and multi-wave execution, not just flat waves.
    pm = ProjectManagerAgent(pm_gateway or FakePlanningGateway([dependent_plan_payload()]))
    research = ResearchAnalystAgent(research_gateway or FakeResearchGateway(research_responses()))
    return AgentRegistry({"project_manager": pm, "research_analyst": research})


@pytest_asyncio.fixture
async def runner_env(integration_services: None):  # type: ignore[no-untyped-def]
    """Worker-side wiring: checkpointer, queue pool, registry with fake LLMs."""
    await checkpoint_mod.init_checkpointer(
        serde=checkpoint_mod.build_serde(ORCHESTRATOR_STATE_TYPES)
    )
    await init_queue()
    set_override(_registry())
    yield
    # Drop the override AND any registry adopted from it so later test files
    # rebuild agents from real settings (a fake registry must never leak).
    clear_override()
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


async def _approvals(workflow_id: UUID) -> list[Approval]:
    async with get_session_factory()() as session:
        return list(
            (
                await session.execute(
                    select(Approval)
                    .where(Approval.workflow_id == workflow_id)
                    .order_by(Approval.requested_at)
                )
            )
            .scalars()
            .all()
        )


async def test_plan_gate_parks_then_approval_completes(
    runner_env: None, project_id: UUID
) -> None:
    workflow_id = await _new_workflow(project_id)

    detail = await WorkflowService().get_workflow(workflow_id)
    assert detail.status == "planning"
    assert detail.tasks == []  # no task until the PM plans

    # Attempt 1: the PM plans, the DAG is persisted, the workflow parks on
    # the plan approval gate.
    await WorkflowRunner(workflow_id).run()

    detail = await WorkflowService().get_workflow(workflow_id)
    assert detail.status == "waiting_approval"
    assert detail.plan is not None and detail.plan.revision == 1
    assert [task.status for task in detail.tasks] == ["pending", "pending"]
    assert detail.tasks[1].depends_on == [detail.tasks[0].id]
    assert [approval.status for approval in await _approvals(workflow_id)] == ["pending"]

    events = await _audit_events(workflow_id)
    assert any(event == "plan_created" for event, _ in events)
    assert any(event == "approval_requested" for event, _ in events)

    # A redelivered job must stay parked (no decision yet, nothing re-created).
    await WorkflowRunner(workflow_id).run()
    detail = await WorkflowService().get_workflow(workflow_id)
    assert detail.status == "waiting_approval"
    assert len(await _approvals(workflow_id)) == 1

    # The human approves; the worker resumes the graph from the checkpoint.
    approval = (await _approvals(workflow_id))[0]
    await ApprovalService().decide(
        approval.id, ApprovalDecisionRequest(decision="approved", reason="lgtm")
    )
    await WorkflowRunner(workflow_id).run()

    detail = await WorkflowService().get_workflow(workflow_id)
    assert detail.status == "completed"
    assert [task.status for task in detail.tasks] == ["done", "done"]
    assert len(detail.agent_runs) == 2
    assert all(run.status == "success" for run in detail.agent_runs)
    # PM plan call (workflow-attributed, no agent run) + 5 calls per task.
    assert detail.usage.calls == 1 + 5 * 2
    final_reports = [a for a in detail.artifacts if a.path.endswith("final_report.json")]
    assert len(final_reports) == 1

    events = await _audit_events(workflow_id)
    assert any(event == "approval_decided" for event, _ in events)
    started_nodes = [payload["node"] for event, payload in events if event == EVENT_NODE_STARTED]
    assert "plan" in started_nodes and "execute_ready" in started_nodes
    # The workflow-level terminal event is present and no task starts after
    # it. (Node start/complete rows are written by the runner's event stream
    # and race with the graph's own audit rows, so ordering against those is
    # deliberately not asserted; task rows come from the graph itself and
    # commit in graph execution order.)
    assert any(event == EVENT_WORKFLOW_COMPLETED for event, _ in events)
    terminal_index = max(
        i for i, (event, _) in enumerate(events) if event in TERMINAL_EVENTS
    )
    assert not any(
        event in (EVENT_TASK_STARTED, EVENT_TASK_FAILED)
        for event, _ in events[terminal_index + 1 :]
    )

    # Every llm_call is workflow-attributed (Phase 2 cost accounting).
    async with get_session_factory()() as session:
        total, attributed = (
            await session.execute(
                select(
                    func.count(),
                    func.count(LlmCall.workflow_id),
                ).where(LlmCall.workflow_id == workflow_id)
            )
        ).one()
    assert total == attributed == 11

    # Terminal workflows refuse further resume attempts.
    with pytest.raises(WorkflowNotResumableError):
        await WorkflowService().resume_workflow(workflow_id)


async def test_plan_rejection_cancels_without_execution(
    runner_env: None, project_id: UUID
) -> None:
    workflow_id = await _new_workflow(project_id)
    await WorkflowRunner(workflow_id).run()

    approval = (await _approvals(workflow_id))[0]
    await ApprovalService().decide(
        approval.id, ApprovalDecisionRequest(decision="rejected", reason="wrong scope")
    )
    await WorkflowRunner(workflow_id).run()

    detail = await WorkflowService().get_workflow(workflow_id)
    assert detail.status == "cancelled"
    assert all(task.status == "pending" for task in detail.tasks)  # never executed
    assert not [run for run in detail.agent_runs]  # no specialist ever ran
    events = await _audit_events(workflow_id)
    assert events[-1][0] == "workflow_cancelled"
    assert events[-1][1]["reason"] == "wrong scope"


async def test_repeated_failures_escalate_and_decision_decides_outcome(
    runner_env: None, project_id: UUID
) -> None:
    """Every specialist attempt fails: bounded retries → replans → escalation
    gate. Approval finishes with partial results; rejection fails the run."""
    workflow_id = await _new_workflow(project_id)
    set_override(_registry(research_gateway=FakeResearchGateway(fail_after=0)))
    await WorkflowRunner(workflow_id).run()

    approval = (await _approvals(workflow_id))[0]
    assert approval.action == "plan_approval"
    await ApprovalService().decide(approval.id, ApprovalDecisionRequest(decision="approved"))
    await WorkflowRunner(workflow_id).run()

    detail = await WorkflowService().get_workflow(workflow_id)
    assert detail.status == "waiting_approval"
    escalations = await _approvals(workflow_id)
    assert [a.action for a in escalations] == ["plan_approval", "failure_escalation"]
    assert "failed_tasks" in (escalations[1].payload_ref or "")

    # Approve the escalation → finish with partial results.
    await ApprovalService().decide(
        escalations[1].id, ApprovalDecisionRequest(decision="approved", reason="ship it")
    )
    await WorkflowRunner(workflow_id).run()
    detail = await WorkflowService().get_workflow(workflow_id)
    assert detail.status == "completed"
    final_reports = [a for a in detail.artifacts if a.path.endswith("final_report.json")]
    assert len(final_reports) == 1

    # Same setup, but REJECT the escalation → workflow failed (with report).
    workflow_id = await _new_workflow(project_id)
    set_override(_registry(research_gateway=FakeResearchGateway(fail_after=0)))
    await WorkflowRunner(workflow_id).run()
    approval = (await _approvals(workflow_id))[0]
    await ApprovalService().decide(approval.id, ApprovalDecisionRequest(decision="approved"))
    await WorkflowRunner(workflow_id).run()
    escalation = [a for a in await _approvals(workflow_id) if a.action == "failure_escalation"][0]
    await ApprovalService().decide(
        escalation.id, ApprovalDecisionRequest(decision="rejected", reason="unsalvageable")
    )
    await WorkflowRunner(workflow_id).run()
    detail = await WorkflowService().get_workflow(workflow_id)
    assert detail.status == "failed"
    assert any(task.status == "failed" for task in detail.tasks)
    events = await _audit_events(workflow_id)
    # Node-completion events also land in the audit trail after the failure is
    # recorded, so assert presence rather than last-row ordering.
    assert any(event_type == "research_failed" for event_type, _ in events)


async def test_edited_plan_is_validated_and_replaces_pending_tasks(
    runner_env: None, project_id: UUID
) -> None:
    """Approving with an edited plan persists it as revision 2."""
    workflow_id = await _new_workflow(project_id)
    await WorkflowRunner(workflow_id).run()
    approval = (await _approvals(workflow_id))[0]

    edited = valid_plan_payload("User trimmed the scope.")
    edited["tasks"] = edited["tasks"][:1]  # one task only
    decision = await ApprovalService().decide(
        approval.id,
        ApprovalDecisionRequest(decision="approved", edited_plan=edited),
    )
    assert decision.workflow_status == "waiting_approval"  # not resumed yet

    await WorkflowRunner(workflow_id).run()
    detail = await WorkflowService().get_workflow(workflow_id)
    assert detail.plan is not None and detail.plan.revision == 2
    assert detail.plan.summary is not None and "trimmed" in detail.plan.summary
    assert len(detail.tasks) == 1
    assert detail.status == "completed"


async def test_invalid_edited_plan_is_rejected(runner_env: None, project_id: UUID) -> None:
    from app.agents.shared.errors import AgentOutputError

    workflow_id = await _new_workflow(project_id)
    await WorkflowRunner(workflow_id).run()
    approval = (await _approvals(workflow_id))[0]

    edited = valid_plan_payload()
    edited["tasks"][1]["depends_on"] = ["nonexistent"]  # semantic violation
    with pytest.raises(AgentOutputError):
        await ApprovalService().decide(
            approval.id,
            ApprovalDecisionRequest(decision="approved", edited_plan=edited),
        )
    # The approval stays pending and can still be decided later.
    assert [a.status for a in await _approvals(workflow_id)] == ["pending"]
