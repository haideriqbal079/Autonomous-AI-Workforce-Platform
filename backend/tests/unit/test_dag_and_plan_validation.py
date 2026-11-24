"""Unit tests: DAG scheduler pure functions + PM plan semantic validation."""

from dataclasses import replace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.agents.orchestrator.scheduler import (
    TaskView,
    all_done,
    can_retry,
    execution_order,
    is_dag_consistent,
    ready_tasks,
    terminally_failed,
    unfinished_tasks,
    wave_bounded,
)
from app.agents.project_manager.schemas import (
    AVAILABLE_SPECIALISTS,
    PlannedTask,
    TaskPlan,
)
from app.agents.shared.validation import validate_task_plan
from tests.fakes import dependent_plan_payload, valid_plan_payload

pytestmark = pytest.mark.unit


def _view(status: str = "pending", deps: list | None = None, attempt: int = 0, retries: int = 3):
    return TaskView(
        id=uuid4(),
        title="t",
        description="d",
        status=status,
        depends_on=deps or [],
        attempt=attempt,
        max_retries=retries,
    )


class TestReadyTasks:
    def test_independent_pending_tasks_are_ready(self) -> None:
        tasks = [_view(), _view()]
        assert len(ready_tasks(tasks)) == 2

    def test_dependency_gates_execution(self) -> None:
        first, second = _view(), _view()
        second = TaskView(
            id=second.id, title=second.title, description=second.description,
            depends_on=[first.id],
        )
        tasks = [first, second]
        assert [t.id for t in ready_tasks(tasks)] == [first.id]
        first = replace(first, status="done")
        tasks = [first, second]
        assert [t.id for t in ready_tasks(tasks)] == [second.id]

    def test_running_and_terminal_tasks_never_ready(self) -> None:
        tasks = [_view("running"), _view("done"), _view("failed")]
        assert ready_tasks(tasks) == []

    def test_partial_dependencies_block(self) -> None:
        a, b, blocked = _view(), _view(), _view()
        blocked = TaskView(
            id=blocked.id, title=blocked.title, description=blocked.description,
            depends_on=[a.id, b.id],
        )
        assert [t.id for t in ready_tasks([a, b, blocked])] == [a.id, b.id]
        a = replace(a, status="done")
        # b becomes ready; blocked stays gated by the still-pending b.
        assert [t.id for t in ready_tasks([a, b, blocked])] == [b.id]


class TestStateQueries:
    def test_all_done_requires_every_task_done_and_nonempty(self) -> None:
        assert all_done([_view("done"), _view("done")]) is True
        assert all_done([]) is False
        assert all_done([_view("done"), _view("pending")]) is False

    def test_unfinished_and_terminally_failed(self) -> None:
        tasks = [_view("done"), _view("running"), _view("failed"), _view("pending")]
        # failed is terminal, so it is not unfinished.
        assert len(unfinished_tasks(tasks)) == 2
        assert [t.status for t in terminally_failed(tasks)] == ["failed"]

    def test_can_retry_is_bounded_by_max_retries(self) -> None:
        assert can_retry(_view(attempt=1, retries=3)) is True
        assert can_retry(_view(attempt=3, retries=3)) is True
        assert can_retry(_view(attempt=4, retries=3)) is False
        assert can_retry(_view(attempt=1, retries=0)) is False

    def test_execution_order_respects_dependencies(self) -> None:
        a, b, c = _view(), _view(), _view()
        b = TaskView(id=b.id, title=b.title, description=b.description, depends_on=[a.id])
        c = TaskView(id=c.id, title=c.title, description=c.description, depends_on=[b.id])
        order = execution_order([c, b, a])
        assert [t.id for t in order] == [a.id, b.id, c.id]

    def test_is_dag_consistent_detects_cycles_and_unknown_deps(self) -> None:
        a, b = _view(), _view()
        cycle_a = TaskView(id=a.id, title=a.title, description=a.description, depends_on=[b.id])
        cycle_b = TaskView(id=b.id, title=b.title, description=b.description, depends_on=[a.id])
        assert is_dag_consistent([cycle_a, cycle_b]) is False
        unknown = TaskView(id=uuid4(), title="t", description="d", depends_on=[uuid4()])
        assert is_dag_consistent([unknown]) is False
        assert is_dag_consistent([a, b]) is True

    def test_wave_bounded_splits_batches(self) -> None:
        tasks = [_view() for _ in range(5)]
        waves = wave_bounded(tasks, 2)()
        assert [len(w) for w in waves] == [2, 2, 1]


class TestPlanValidation:
    def test_valid_plans_pass(self) -> None:
        for payload in (valid_plan_payload(), dependent_plan_payload()):
            errors = validate_task_plan(TaskPlan.model_validate(payload))
            assert errors == []

    def test_unknown_dependency_and_self_dependency_rejected(self) -> None:
        payload = valid_plan_payload()
        payload["tasks"][0]["depends_on"] = ["nonexistent"]
        errors = validate_task_plan(TaskPlan.model_validate(payload))
        assert any("nonexistent" in error for error in errors)

        payload = valid_plan_payload()
        payload["tasks"][0]["depends_on"] = ["scan-a"]
        errors = validate_task_plan(TaskPlan.model_validate(payload))
        assert any("itself" in error for error in errors)

    def test_duplicate_keys_rejected(self) -> None:
        payload = valid_plan_payload()
        payload["tasks"][1]["key"] = "scan-a"
        errors = validate_task_plan(TaskPlan.model_validate(payload))
        assert any("duplicate" in error for error in errors)

    def test_unavailable_agent_rejected(self) -> None:
        # ``software_engineer`` is a live specialist now, so an unknown name is
        # what the allowlist must reject.
        unknown = "definitely_not_an_agent"
        payload = valid_plan_payload()
        payload["tasks"][0]["assigned_agent"] = unknown
        # Schema level: the Pydantic validator is the first authority.
        with pytest.raises(ValidationError):
            TaskPlan.model_validate(payload)

        # Semantic level: a plan object built without the schema validator
        # (e.g. from a checkpoint) is still caught by validate_task_plan.
        task = PlannedTask.model_construct(
            key="scan-a",
            title="Scan A",
            description="d",
            acceptance_criteria=["x"],
            assigned_agent=unknown,
            depends_on=[],
        )
        second = PlannedTask.model_construct(
            key="scan-b",
            title="Scan B",
            description="d",
            acceptance_criteria=["y"],
            assigned_agent="research_analyst",
            depends_on=[],
        )
        plan = TaskPlan.model_construct(strategy="s", tasks=[task, second])
        errors = validate_task_plan(plan)
        assert any("unavailable agent" in error for error in errors)

    def test_every_available_specialist_is_accepted(self) -> None:
        """Guards this file against re-staling when the allowlist widens."""
        for agent in AVAILABLE_SPECIALISTS:
            payload = valid_plan_payload()
            payload["tasks"][0]["assigned_agent"] = agent
            TaskPlan.model_validate(payload)

    def test_cycle_rejected(self) -> None:
        payload = valid_plan_payload()
        payload["tasks"][0]["depends_on"] = ["scan-b"]
        payload["tasks"][1]["depends_on"] = ["scan-a"]
        errors = validate_task_plan(TaskPlan.model_validate(payload))
        assert any("cycle" in error for error in errors)

    def test_longer_cycle_detected(self) -> None:
        payload = valid_plan_payload()
        payload["tasks"][0]["key"] = "a"
        payload["tasks"][1]["key"] = "b"
        payload["tasks"].append(
            {
                "key": "c",
                "title": "C",
                "description": "d",
                "acceptance_criteria": ["x"],
                "assigned_agent": "research_analyst",
                "depends_on": ["a", "b"],
            }
        )
        payload["tasks"][0]["depends_on"] = ["c"]
        errors = validate_task_plan(TaskPlan.model_validate(payload))
        assert any("cycle" in error for error in errors)
