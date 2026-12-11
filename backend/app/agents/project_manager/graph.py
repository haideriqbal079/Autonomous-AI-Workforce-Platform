"""Project Manager planning: agent + LangGraph definition.

The PM is one structured LLM call (no tools, no internal loop), so the graph
is a single ``plan`` node. Semantic validation + one repair retry live in
``ProjectManagerAgent.plan`` so the supervisor's plan/replan nodes and the
approval-edit path reuse the exact same validation authority.
"""

from __future__ import annotations

import json
import logging
from functools import partial
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agents.project_manager import prompts
from app.agents.project_manager.schemas import TaskPlan
from app.agents.shared.base import BaseAgent
from app.agents.shared.errors import AgentOutputError
from app.agents.shared.validation import validate_task_plan
from app.core.logging import log_extra

logger = logging.getLogger(__name__)

PLAN_MAX_TOKENS = 6000


class PlanState(TypedDict, total=False):
    """State of the standalone PM plan graph."""

    goal: str
    supplied_context: str
    datasets: list[dict[str, Any]]
    plan: TaskPlan


class ReplanInputs(TypedDict, total=False):
    """Context for a replan call (remaining work only)."""

    completed: list[dict[str, Any]]
    failed: list[dict[str, Any]]
    pending: list[dict[str, Any]]
    error_feedback: str


async def plan_node(state: PlanState, agent: ProjectManagerAgent) -> dict[str, Any]:
    plan = await agent.plan(
        state["goal"],
        state.get("supplied_context", ""),
        datasets=state.get("datasets", []),
    )
    return {"plan": plan}


def build_plan_graph(
    agent: ProjectManagerAgent,
) -> CompiledStateGraph[PlanState, None, PlanState, PlanState]:
    """Compile the single-node PM graph (standalone execution/testing)."""
    graph = StateGraph(PlanState)
    graph.add_node("plan", partial(plan_node, agent=agent))
    graph.set_entry_point("plan")
    graph.add_edge("plan", END)
    return graph.compile()


class ProjectManagerAgent(BaseAgent):
    name = "project_manager"

    async def plan(
        self,
        goal: str,
        supplied_context: str = "",
        *,
        replan: ReplanInputs | None = None,
        datasets: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    ) -> TaskPlan:
        """Produce a semantically valid task DAG.

        Schema validation happens in ``complete_structured`` (JSON retry);
        semantic validation (keys/dependencies/cycles/agents) here, with one
        repair retry feeding the violations back. A plan that is still invalid
        after repair is an agent failure — the workflow fails honestly.
        """
        user_prompt = (
            _replan_prompt(goal, replan, datasets)
            if replan is not None
            else prompts.plan_prompt(goal, supplied_context, datasets)
        )
        plan = await self.complete_structured(
            node="plan",
            system=prompts.SYSTEM_PROMPT,
            user=user_prompt,
            schema=TaskPlan,
            max_tokens=PLAN_MAX_TOKENS,
        )
        errors = validate_task_plan(plan)
        if not errors:
            logger.info(
                "pm plan complete",
                extra=log_extra(agent=self.name, tasks=len(plan.tasks)),
            )
            return plan

        logger.warning(
            "pm plan failed semantic validation; repairing once",
            extra=log_extra(agent=self.name, errors=errors),
        )
        repair_prompt = (
            f"{user_prompt}\n\nYour previous plan violated these rules: {errors}\n"
            "Produce a corrected plan that fixes every listed violation.\n\nNode: plan"
        )
        repaired = await self.complete_structured(
            node="plan",
            system=prompts.SYSTEM_PROMPT,
            user=repair_prompt,
            schema=TaskPlan,
            max_tokens=PLAN_MAX_TOKENS,
        )
        errors = validate_task_plan(repaired)
        if errors:
            raise AgentOutputError("plan", f"plan failed semantic validation: {errors}")
        return repaired


def _replan_prompt(
    goal: str,
    replan: ReplanInputs,
    datasets: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
) -> str:
    return prompts.replan_prompt(
        goal,
        json.dumps(replan.get("completed", []), ensure_ascii=False),
        json.dumps(replan.get("failed", []), ensure_ascii=False),
        json.dumps(replan.get("pending", []), ensure_ascii=False),
        str(replan.get("error_feedback", "")),
        datasets,
    )
