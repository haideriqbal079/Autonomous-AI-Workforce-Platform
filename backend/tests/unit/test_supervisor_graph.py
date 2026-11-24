"""Graph tests for the supervisor (no LLM, no DB): the orchestration safety net.

Runs the real LangGraph supervisor (plan → plan_gate → execute_ready →
evaluate → replan/escalate → finish) against fakes through an in-memory
checkpointer, mirroring the worker runner's interrupt/resume flow:

* plan → persist → approval interrupt (worker parks at waiting_approval)
* resume with the approval decision drives execution/aggregation
* replan is bounded; exhausted retries route to the escalation gate
* plan rejection cancels; escalation rejection fails; escalation approval
  finishes with partial results
* the per-workflow token budget aborts at the gateway boundary

These tests verify routing/resume behavior, not DB effects (integration
tests cover the Postgres-backed store idempotency).
"""

import dataclasses
from typing import Any, ClassVar

import pytest
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from app.agents.orchestrator.graph import (
    PLAN_GATE,
    build_supervisor_graph,
    resume_command,
)
from app.agents.orchestrator.scheduler import TaskView
from app.agents.project_manager.agent import ProjectManagerAgent
from app.agents.research_analyst.agent import ResearchAnalystAgent
from app.agents.shared.base import BaseAgent
from app.agents.shared.tasks import ArtifactDraft, TaskContext, TaskOutcome
from app.agents.shared.tracking import BudgetExceededError, BudgetTracker, TrackingGateway
from app.core.config import get_settings
from tests.fakes import (
    FakeLlmCallSink,
    FakeOrchestrationStore,
    FakePlanningGateway,
    FakeResearchGateway,
    dependent_plan_payload,
    research_responses,
    valid_plan_payload,
)

pytestmark = pytest.mark.unit

CONFIG = {"configurable": {"thread_id": "wf-test"}}


class TokenHeavyPlanningGateway(FakePlanningGateway):
    """PM gateway whose calls burn tokens (budget test)."""

    async def complete(self, messages: Any, **kwargs: Any) -> Any:
        response = await super().complete(messages, **kwargs)
        return dataclasses.replace(
            response, prompt_tokens=10_000, completion_tokens=1_000
        )


def _make(
    plan_payloads: list[dict[str, Any]] | None = None,
    *,
    max_replans: int = 2,
    max_parallel: int = 3,
    max_retries: int = 1,
    specialist_fail_after: int | None = None,
    budget: BudgetTracker | None = None,
) -> tuple[Any, FakeOrchestrationStore]:
    """Build (graph, store) with fakes wired the way the runner does.

    ``specialist_fail_after`` crashes every specialist graph call after N
    total gateway calls (0 = always fails), simulating a broken agent.
    """
    if plan_payloads is None:
        plan_payloads = [valid_plan_payload()]
    pm_gateway = FakePlanningGateway(plan_payloads)
    if budget is not None:
        pm_gateway = TrackingGateway(pm_gateway, FakeLlmCallSink(), budget=budget)  # type: ignore[arg-type]
    pm = ProjectManagerAgent(pm_gateway)  # type: ignore[arg-type]

    store = FakeOrchestrationStore(max_retries=max_retries)

    class CrashingGateway(FakeResearchGateway):
        async def complete(self, messages: Any, **kwargs: Any) -> Any:
            raise RuntimeError("simulated crash at node understand")

    dispatches = {"n": 0}

    def specialists(agent_name: str) -> BaseAgent:
        # ``specialist_fail_after`` bounds how many task DISPATCHES get a
        # crashing gateway (0 = every dispatch fails; N = the first N).
        crash = False
        if specialist_fail_after is not None:
            dispatches["n"] += 1
            crash = specialist_fail_after == 0 or dispatches["n"] <= specialist_fail_after
        gateway: Any = CrashingGateway(research_responses()) if crash else FakeResearchGateway(
            research_responses()
        )
        tracking = TrackingGateway(gateway, FakeLlmCallSink(), budget=budget)
        return ResearchAnalystAgent(tracking)  # type: ignore[arg-type]

    graph = build_supervisor_graph(
        pm=pm,
        specialists=specialists,
        store=store,
        budget=budget,
        call_sink_factory=lambda run_id: FakeLlmCallSink(),
        max_parallel_tasks=max_parallel,
        max_replans=max_replans,
        checkpointer=MemorySaver(),
    )
    return graph, store


async def _drive(graph: Any, store: FakeOrchestrationStore, initial: dict[str, Any]) -> Any:
    """Run once (expect the plan approval interrupt), approve, and resume."""
    await graph.ainvoke(initial, CONFIG)
    snapshot = await graph.aget_state(CONFIG)
    assert snapshot.next == (PLAN_GATE,), "must park on the plan approval gate"
    store.decision = {"decision": "approved", "reason": "looks good"}
    return await graph.ainvoke(resume_command(store.decision), CONFIG)


@pytest.fixture(autouse=True)
def artifacts_dir(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Route task report artifacts to a temp dir (no repo pollution)."""
    monkeypatch.setattr(get_settings(), "artifacts_dir", str(tmp_path))


class TestPlanApprovalGate:
    async def test_first_run_persists_plan_and_parks_at_approval(self) -> None:
        graph, store = _make([dependent_plan_payload()])
        await graph.ainvoke({"goal": "Assess the pilot.", "context": "ctx"}, CONFIG)
        snapshot = await graph.aget_state(CONFIG)
        assert snapshot.next == (PLAN_GATE,)
        assert [plan.strategy for plan in store.plans] == ["Sequential dependency."]
        assert store.task_order == ["scan-a", "scan-b"]
        assert all(state["status"] == "pending" for state in store.tasks.values())
        assert ("approval_requested", {"action": "plan_approval"}) in store.events
        # No task has started while waiting for a human.
        assert not [event for event in store.events if event[0].startswith("task_")]

    async def test_approval_runs_dag_and_completes(self) -> None:
        graph, store = _make([dependent_plan_payload()])
        await _drive(graph, store, {"goal": "Assess the pilot.", "context": "ctx"})
        assert store.completed is True
        assert [store.tasks[key]["status"] for key in store.task_order] == ["done", "done"]
        assert len(store.final_reports) == 1
        # Dependent task received its upstream artifact summary as context.
        summaries = await store.input_summaries(store.tasks["scan-b"]["id"])
        assert summaries, "dependency artifact must be supplied as input context"
        events = [name for name, _ in store.events]
        assert events.count("task_completed") == 2

    async def test_rejection_cancels_without_execution(self) -> None:
        graph, store = _make()
        await graph.ainvoke({"goal": "Assess the pilot."}, CONFIG)
        store.decision = {"decision": "rejected", "reason": "wrong scope"}
        await graph.ainvoke(resume_command(store.decision), CONFIG)
        snapshot = await graph.aget_state(CONFIG)
        assert snapshot.values["plan_rejected"] is True
        assert snapshot.values["failure_note"] == "wrong scope"
        assert not [event for event in store.events if event[0].startswith("task_")]
        assert store.completed is False  # runner maps this to cancelled

    async def test_parallel_independent_tasks_share_a_wave(self) -> None:
        graph, store = _make(max_parallel=2)
        await _drive(graph, store, {"goal": "Assess the pilot."})
        started = [i for i, (name, _) in enumerate(store.events) if name == "task_started"]
        completed = [i for i, (name, _) in enumerate(store.events) if name == "task_completed"]
        # Both tasks start before either completes → they ran concurrently.
        assert len(started) == 2 and started[1] < completed[0]

    async def test_bounded_parallelism_serializes_waves(self) -> None:
        graph, store = _make(max_parallel=1)
        await _drive(graph, store, {"goal": "Assess the pilot."})
        order = [name for name, _ in store.events]
        first_start = order.index("task_started")
        first_complete = order.index("task_completed")
        second_start = order.index("task_started", first_start + 1)
        assert first_complete < second_start, "semaphore(1) must serialize tasks"


class TestReplanAndEscalation:
    async def test_repeated_failures_replan_bounded_then_escalate(self) -> None:
        graph, store = _make(
            [
                valid_plan_payload(),
                valid_plan_payload("Replan 1."),
                valid_plan_payload("Replan 2."),
            ],
            max_replans=2,
            max_retries=0,  # every attempt fails terminally
            specialist_fail_after=0,
        )
        await _drive(graph, store, {"goal": "Assess the pilot."})
        # Two replans were persisted after the initial plan…
        assert [plan.strategy for plan in store.plans] == [
            "Two independent scans then synthesis.",
            "Replan 1.",
            "Replan 2.",
        ]
        # …and the escalation gate is now waiting for a human.
        snapshot = await graph.aget_state(CONFIG)
        assert snapshot.next == ("escalate_gate",)
        assert ("approval_requested", {"action": "failure_escalation"}) in store.events

    async def test_escalation_rejection_fails_the_workflow(self) -> None:
        graph, store = _make(
            [valid_plan_payload(), valid_plan_payload(), valid_plan_payload()],
            max_replans=2,
            max_retries=0,
            specialist_fail_after=0,
        )
        await _drive(graph, store, {"goal": "Assess the pilot."})
        store.decision = {"decision": "rejected", "reason": "not salvageable"}
        await graph.ainvoke(resume_command(store.decision), CONFIG)
        snapshot = await graph.aget_state(CONFIG)
        assert snapshot.values["escalation_rejected"] is True
        assert store.completed is False  # runner maps this to failed
        assert ("task_failed", {"task": "Scan A", "retrying": False}) in store.events

    async def test_escalation_approval_finishes_with_partial_results(self) -> None:
        graph, store = _make(
            [valid_plan_payload(), valid_plan_payload(), valid_plan_payload()],
            max_replans=2,
            max_retries=0,
            specialist_fail_after=0,
        )
        await _drive(graph, store, {"goal": "Assess the pilot."})
        store.decision = {"decision": "approved", "reason": "ship what we have"}
        await graph.ainvoke(resume_command(store.decision), CONFIG)
        assert store.completed is True
        report = store.final_reports[-1]
        assert report["note"] == "completed after approved failure escalation"
        assert all(task["status"] == "failed" for task in report["tasks"])

    async def test_single_failure_recovers_by_replan(self) -> None:
        """One task fails terminally; the PM replans the rest to done."""
        graph, store = _make(
            [valid_plan_payload(), valid_plan_payload("Recovery plan.")],
            max_replans=2,
            max_retries=0,  # a failed attempt is terminal immediately
            specialist_fail_after=1,  # the first dispatch crashes
        )
        await _drive(graph, store, {"goal": "Assess the pilot."})
        assert store.completed is True
        assert [plan.strategy for plan in store.plans] == [
            "Two independent scans then synthesis.",
            "Recovery plan.",
        ]
        assert len(store.final_reports) == 1


class TestBudgetEnforcement:
    async def test_budget_exceeded_during_planning_aborts(self) -> None:
        """Once the shared per-workflow budget is exhausted, the next gateway
        call aborts the run at the boundary — including the PM's own."""
        budget = BudgetTracker(cap=10_000)
        pm = ProjectManagerAgent(
            TrackingGateway(
                TokenHeavyPlanningGateway([valid_plan_payload()]),
                FakeLlmCallSink(),
                budget=budget,
            )  # type: ignore[arg-type]
        )
        store = FakeOrchestrationStore()
        graph = build_supervisor_graph(
            pm=pm,
            specialists=lambda name: ResearchAnalystAgent(
                FakeResearchGateway(research_responses())
            ),
            store=store,
            budget=budget,
            call_sink_factory=lambda run_id: FakeLlmCallSink(),
            checkpointer=MemorySaver(),
        )
        with pytest.raises(BudgetExceededError) as excinfo:
            await graph.ainvoke({"goal": "Assess the pilot."}, CONFIG)
        assert excinfo.value.cap == 10_000
        assert budget.used > budget.cap
        assert store.completed is False
        assert not store.final_reports


class TestResumeDecisionContract:
    async def test_redelivery_without_decision_is_a_noop(self) -> None:
        graph, store = _make()
        await graph.ainvoke({"goal": "Assess the pilot."}, CONFIG)
        # A redelivered worker job reads the decision (None) and must not
        # resume the interrupt; the runner checks this before invoking.
        assert await store.get_resume_decision() is None
        snapshot = await graph.aget_state(CONFIG)
        assert snapshot.next == (PLAN_GATE,)

    async def test_resume_command_wraps_decision(self) -> None:
        decision = {"decision": "approved", "reason": None}
        command = resume_command(decision)
        assert command.resume == decision
        assert isinstance(command, Command)


class StubSpecialist(BaseAgent):
    """Minimal specialist double: no LLM, records the dispatch context.

    Registered under ``research_analyst`` (the plan's only assignable agent
    until later milestones widen ``AVAILABLE_SPECIALISTS``) — proving the
    orchestrator dispatches ANY BaseAgent through ``execute_task`` instead of
    hard-coding the researcher."""

    name = "research_analyst"

    # Class-level: ``with_tracking`` rebuilds the agent per dispatch, so the
    # recordings must be shared across the rebuilt copies.
    received: ClassVar[list[tuple[TaskView, dict[str, str]]]] = []

    def __init__(self, gateway: Any, **kwargs: Any) -> None:
        super().__init__(gateway, **kwargs)

    async def execute_task(self, task: TaskView, context: TaskContext) -> TaskOutcome:
        self.received.append((task, dict(context)))
        slug = task.title.lower().replace(" ", "-")
        return TaskOutcome(
            summary=f"stub result for {task.title}",
            artifacts=[
                ArtifactDraft(
                    name=f"{slug}-notes.txt",
                    kind="data",
                    content={"title": task.title},
                ),
                ArtifactDraft(name="report.json", kind="report", content={"done": True}),
            ],
        )


class TestSpecialistDispatch:
    async def test_dispatches_any_baseagent_through_execute_task(self) -> None:
        """The generalized seam: resolver → with_tracking → execute_task →
        TaskOutcome → store.complete_task (multi-artifact, no researcher)."""
        store = FakeOrchestrationStore()
        pm = ProjectManagerAgent(FakePlanningGateway([dependent_plan_payload()]))
        StubSpecialist.received.clear()
        specialist = StubSpecialist(FakeResearchGateway(research_responses()))
        graph = build_supervisor_graph(
            pm=pm,
            specialists=lambda name: specialist,
            store=store,
            budget=None,
            call_sink_factory=lambda run_id: FakeLlmCallSink(),
            checkpointer=MemorySaver(),
        )
        await _drive(graph, store, {"goal": "Assess the pilot.", "context": "ctx"})
        assert store.completed is True
        # Every task completed with BOTH artifacts persisted by the store.
        assert store.artifact_names == [
            "scan-a-notes.txt",
            "report.json",
            "scan-b-notes.txt",
            "report.json",
        ]
        assert [task.title for task, _ in StubSpecialist.received] == ["Scan A", "Scan B"]
        # First dispatch: the composed instruction, no upstream context.
        first_task, first_context = StubSpecialist.received[0]
        assert first_task.assigned_agent == "research_analyst"
        assert first_context["instruction"] == (
            "Scan A. Analyze supplied context for dimension A. "
            "Acceptance criteria: Dimension A covered."
        )
        assert first_context["supplied_context"] == ""
        # Dependent dispatch received its upstream artifact summaries.
        _, second_context = StubSpecialist.received[1]
        assert "summary of Scan A" in second_context["supplied_context"]
