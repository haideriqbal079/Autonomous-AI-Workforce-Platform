"""Golden-task eval for the Project Manager (docs/TESTING.md).

One fixed planning task, graded by executable checks (no LLM judge):

1. ``ProjectManagerAgent.plan`` completes and returns a ``TaskPlan``.
2. The plan passes the shared semantic validation (unique keys, resolvable
   dependencies, acyclic DAG, available specialists only).
3. Every task is self-contained: description and acceptance criteria are
   concrete enough for a specialist to execute without extra context.
4. Independent work is parallelizable: at least two tasks are not gated by
   any other task (the goal below does not force strict sequencing).

Needs real credentials: skipped unless ``GROQ_API_KEY`` is set. Run via
``uv run pytest tests/evals`` (nightly / pre-PR for touched agents).
"""

import os

import pytest

from app.agents.project_manager.agent import ProjectManagerAgent
from app.agents.project_manager.schemas import TaskPlan
from app.agents.shared.validation import validate_task_plan
from app.integrations.llm_gateway import LlmGateway

pytestmark = pytest.mark.eval

GOAL = (
    "Assess whether our internal pilot program is ready to expand to a second "
    "team, and produce an evidence-based recommendation."
)
CONTEXT = (
    "pilot-summary: The pilot ran 6 weeks with 12 engineers on team A. "
    "Adoption reached 9 of 12 users by week 4. Satisfaction averaged 4.1/5. "
    "No critical incidents; two users reported slow onboarding."
)

MIN_DESCRIPTION_CHARS = 20
MIN_CRITERION_CHARS = 8


def _agent() -> ProjectManagerAgent | None:
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return None
    from app.core.config import get_settings

    settings = get_settings()
    gateway = LlmGateway(
        provider=settings.llm_provider,
        api_key=api_key,
        base_url=settings.groq_base_url,
        model=settings.project_manager_model or settings.groq_model,
        max_retries=settings.llm_max_retries,
        timeout=settings.llm_timeout_seconds,
    )
    return ProjectManagerAgent(gateway)


async def test_planning_golden_task() -> None:
    agent = _agent()
    if agent is None:
        pytest.skip("GROQ_API_KEY not set; golden-task eval needs real credentials")

    plan = await agent.plan(GOAL, CONTEXT)

    # 1. Shape: a strategy plus a bounded task DAG.
    assert plan.strategy.strip()
    assert 1 <= len(plan.tasks) <= 12

    # 2. Semantic validity (same authority the supervisor gates on).
    assert validate_task_plan(plan) == []

    # 3. Self-contained tasks with concrete, checkable criteria.
    for task in plan.tasks:
        assert len(task.description) >= MIN_DESCRIPTION_CHARS
        assert 1 <= len(task.acceptance_criteria) <= 5
        for criterion in task.acceptance_criteria:
            assert len(criterion) >= MIN_CRITERION_CHARS

    # 4. The goal leaves room for parallel work: at least two tasks must be
    #    startable immediately (empty depends_on).
    startable = [task for task in plan.tasks if not task.depends_on]
    assert len(startable) >= 2, "plan over-serializes independent work"

    assert isinstance(plan, TaskPlan)
