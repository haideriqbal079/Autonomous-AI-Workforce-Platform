"""Unit tests: Project Manager planning (repair loop) + budget enforcement.

The PM is one structured LLM call with semantic validation and one repair
retry — these tests pin that loop, the honest failure when repair fails, and
the per-workflow token budget charged at the gateway boundary.
"""

import pytest

from app.agents.project_manager.agent import ProjectManagerAgent
from app.agents.shared.errors import AgentOutputError
from app.agents.shared.tracking import BudgetExceededError, BudgetTracker, TrackingGateway
from app.integrations.llm_gateway import LLMError, LLMResponse
from tests.fakes import (
    FakePlanningGateway,
    fake_sink,
    invalid_plan_payload,
    valid_plan_payload,
)

pytestmark = pytest.mark.unit


def _agent(payloads: list[dict], *, fail_after: int | None = None) -> ProjectManagerAgent:
    """Helper for the crash/replan tests that don't need gateway introspection."""
    return ProjectManagerAgent(FakePlanningGateway(payloads, fail_after=fail_after))



class TestPlanning:
    async def test_valid_plan_single_call(self) -> None:
        gateway = FakePlanningGateway([valid_plan_payload()])
        plan = await ProjectManagerAgent(gateway).plan("Assess X")
        assert [task.key for task in plan.tasks] == ["scan-a", "scan-b"]
        assert gateway.calls == ["plan"]

    async def test_invalid_plan_repaired_once(self) -> None:
        gateway = FakePlanningGateway([invalid_plan_payload(), valid_plan_payload()])
        plan = await ProjectManagerAgent(gateway).plan("Assess X")
        assert [task.key for task in plan.tasks] == ["scan-a", "scan-b"]
        assert gateway.calls == ["plan", "plan"]

    async def test_unrepairable_plan_raises_agent_output_error(self) -> None:
        gateway = FakePlanningGateway([invalid_plan_payload(), invalid_plan_payload()])
        with pytest.raises(AgentOutputError):
            await ProjectManagerAgent(gateway).plan("Assess X")

    async def test_gateway_crash_propagates(self) -> None:
        agent = _agent([valid_plan_payload()], fail_after=0)
        with pytest.raises(RuntimeError, match="simulated crash"):
            await agent.plan("Assess X")

    async def test_replan_uses_replan_prompt(self) -> None:
        gateway = FakePlanningGateway([valid_plan_payload("Recovery plan.")])
        agent = ProjectManagerAgent(gateway)
        plan = await agent.plan(
            "Assess X",
            replan={
                "completed": [{"title": "done task"}],
                "failed": [{"title": "boom", "error": "RuntimeError"}],
                "pending": [],
                "error_feedback": "replace failed work",
            },
        )
        assert plan.strategy == "Recovery plan."
        assert gateway.calls == ["plan"]


class TestBudget:
    async def test_tracker_charges_and_raises_at_cap(self) -> None:
        tracker = BudgetTracker(cap=100)
        tracker.charge(60)
        tracker.charge(39)
        assert tracker.used == 99
        with pytest.raises(BudgetExceededError):
            tracker.charge(2)

    async def test_tracking_gateway_charges_after_successful_call(self) -> None:
        class RecordingSink:
            def __init__(self) -> None:
                self.records: list[object] = []

            async def record(self, record: object) -> None:
                self.records.append(record)

        sink = RecordingSink()
        gateway = FakePlanningGateway([valid_plan_payload()])
        tracker = BudgetTracker(cap=10)
        tracking = TrackingGateway(gateway, sink, budget=tracker)  # type: ignore[arg-type]
        response = await tracking.complete([{"role": "user", "content": "x\nNode: plan"}])
        assert isinstance(response, LLMResponse)
        assert tracker.used == response.prompt_tokens + response.completion_tokens
        assert len(sink.records) == 1  # the call is recorded before the raise

    async def test_budget_exceeded_aborts_at_gateway(self) -> None:
        tracker = BudgetTracker(cap=1)
        tracker.used = 9999  # pre-charged (shared tracker across agents)
        agent = ProjectManagerAgent(
            TrackingGateway(
                FakePlanningGateway([valid_plan_payload()]), fake_sink(), budget=tracker
            )
        )
        with pytest.raises(BudgetExceededError) as excinfo:
            await agent.plan("Assess X")
        assert excinfo.value.cap == 1
        assert isinstance(excinfo.value, LLMError)
