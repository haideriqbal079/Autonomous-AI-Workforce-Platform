"""LangGraph supervisor graph (docs/ARCHITECTURE.md §5).

    plan → plan_gate → execute_ready → evaluate ─┬→ execute_ready (next wave)
                                                 ├→ replan → execute_ready
                                                 ├→ escalate_gate ─┬→ finish
                                                 │                 └→ END
                                                 └→ finish → END

One node per orchestration step; specialist agents are invoked inside
``execute_ready`` with bounded parallelism. The two human gates (plan
approval, failure escalation) call LangGraph ``interrupt()``; every node
transition is checkpointed (thread = workflow id) so a killed worker resumes
from the last good state and an interrupt waits for the approvals API.

Resume contract: nodes containing ``interrupt()`` re-execute on resume, so
every store side effect before the interrupt is idempotent (plan revision /
pending approval existence keys).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from functools import partial
from typing import Any, TypedDict
from uuid import UUID

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, interrupt

from app.agents.orchestrator.scheduler import (
    TaskView,
    all_done,
    ready_tasks,
    terminally_failed,
)
from app.agents.orchestrator.state import OrchestratorState
from app.agents.orchestrator.store import (
    ESCALATION_APPROVAL_ACTION,
    PLAN_APPROVAL_ACTION,
    OrchestrationStoreProtocol,
    escalation_summary,
)
from app.agents.project_manager.graph import ProjectManagerAgent, ReplanInputs
from app.agents.research_analyst.agent import ResearchAnalystAgent
from app.agents.research_analyst.schemas import ResearchReport
from app.core.logging import log_extra

logger = logging.getLogger(__name__)

ROUTE_EXECUTE = "execute"
ROUTE_REPLAN = "replan"
ROUTE_ESCALATE = "escalate"
ROUTE_FINISH = "finish"

PLAN_GATE = "plan_gate"
EXECUTE_READY = "execute_ready"
EVALUATE = "evaluate"
REPLAN = "replan"
ESCALATE_GATE = "escalate_gate"
FINISH = "finish"

SpecialistResolver = Callable[[str], ResearchAnalystAgent]


def _instruction_for(task: TaskView) -> str:
    criteria = "; ".join(task.acceptance_criteria)
    return f"{task.title}. {task.description} Acceptance criteria: {criteria}."


PLAN = "plan"


async def plan_node(
    state: OrchestratorState, pm: ProjectManagerAgent, store: OrchestrationStoreProtocol
) -> dict[str, Any]:
    """Project Manager produces the validated task DAG and it is persisted
    (artifact + task rows) BEFORE the gate: this node runs once per plan, so
    re-executed-on-resume gate code never re-persists a stale plan (user
    edits land as a new revision via the approvals service)."""
    plan = await pm.plan(state["goal"], state.get("context", ""))
    revision = await store.persist_plan(plan)
    return {"plan": plan, "plan_revision": revision}


async def plan_gate_node(
    state: OrchestratorState, store: OrchestrationStoreProtocol
) -> dict[str, Any]:
    """Request human approval of the plan and wait for the decision.

    On resume the node re-executes: ensure_plan_approval is a no-op (the
    approval row exists), and ``interrupt`` returns the approvals API's
    decision. No plan persistence happens here (see plan_node).
    """
    approval_id = await store.ensure_plan_approval()
    decision: Any = interrupt(
        {
            "action": PLAN_APPROVAL_ACTION,
            "approval_id": str(approval_id),
            "revision": state.get("plan_revision"),
        }
    )
    if not isinstance(decision, dict) or decision.get("decision") != "approved":
        return {"plan_rejected": True, "failure_note": _decision_reason(decision)}
    return {}


async def execute_ready_node(
    state: OrchestratorState,
    store: OrchestrationStoreProtocol,
    specialists: Callable[[str], ResearchAnalystAgent],
    max_parallel: int,
    budget: Any,
    call_sink_factory: Callable[[UUID], Any],
) -> dict[str, Any]:
    """Dispatch every dependency-satisfied pending task (bounded parallelism).

    A task attempt: agent_run row → specialist subgraph run → artifact +
    done, or a recorded failure (retry re-queues the task; terminal failure
    marks it failed). DB status is the idempotency key: re-executed nodes
    (worker crash mid-wave) never redo completed tasks.
    """
    from app.agents.shared.tracking import TrackingGateway
    from app.services.artifacts import write_report_file

    tasks = await store.load_tasks()
    ready = ready_tasks(tasks)
    if not ready:
        return {}

    semaphore = asyncio.Semaphore(max_parallel)

    async def run_one(task: TaskView) -> None:
        async with semaphore:
            agent = specialists(task.assigned_agent)
            agent_run_id = await store.begin_task(task.id, agent.name)
            try:
                summaries = await store.input_summaries(task.id)
                supplied_context = "\n".join(
                    f"{label}: {summary}" for label, summary in summaries
                )
                tracking = TrackingGateway(
                    agent.gateway,
                    call_sink_factory(agent_run_id),
                    budget=budget,
                )
                run_agent = ResearchAnalystAgent(
                    tracking, model=agent.model, temperature=agent.temperature
                )
                report: ResearchReport = await run_agent.run(
                    question=_instruction_for(task), supplied_context=supplied_context
                )
                artifact_path = write_report_file(agent_run_id, report)
                usage = _usage_dict(tracking)
                await store.complete_task(
                    task.id,
                    agent_run_id,
                    agent=agent.name,
                    report=report,
                    artifact_path=artifact_path,
                    usage=usage,
                )
            except Exception as exc:
                await store.fail_task(
                    task.id,
                    agent_run_id,
                    agent=agent.name,
                    error=f"{type(exc).__name__}: {exc}",
                )

    await asyncio.gather(*(run_one(task) for task in ready))
    logger.info(
        "wave executed",
        extra=log_extra(
            workflow_id=str(getattr(store, "workflow_id", "")), tasks=len(ready)
        ),
    )
    return {}


def _usage_dict(tracking: Any) -> dict[str, int]:
    usage = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    for call in tracking.calls:
        if call.status != "success":
            continue
        usage["calls"] += 1
        usage["prompt_tokens"] += call.prompt_tokens
        usage["completion_tokens"] += call.completion_tokens
        usage["total_tokens"] += call.total_tokens
    return usage


async def evaluate_node(
    state: OrchestratorState,
    store: OrchestrationStoreProtocol,
    max_replans: int,
) -> dict[str, Any]:
    """Decide the next step from DB task statuses (source of truth)."""
    tasks = await store.load_tasks()
    if all_done(tasks):
        route = ROUTE_FINISH
    elif terminally_failed(tasks):
        route = ROUTE_REPLAN if state.get("replans", 0) < max_replans else ROUTE_ESCALATE
    else:
        route = ROUTE_EXECUTE
    return {"route": route}


async def replan_node(
    state: OrchestratorState,
    store: OrchestrationStoreProtocol,
    pm: ProjectManagerAgent,
) -> dict[str, Any]:
    """PM re-plans the remaining work (bounded); the new plan replaces
    not-yet-started tasks. Completed/failed rows are kept and reported."""
    summaries = await store.task_summaries()
    plan = await pm.plan(
        state["goal"],
        state.get("context", ""),
        replan=ReplanInputs(
            completed=summaries.get("done", []),
            failed=summaries.get("failed", []),
            pending=summaries.get("pending", []),
            error_feedback="The previous plan's failed tasks (listed above) must be "
            "replaced or re-scoped so the workflow can complete.",
        ),
    )
    revision = await store.persist_plan(plan)
    replans = state.get("replans", 0) + 1
    logger.info(
        "workflow replanned",
        extra=log_extra(
            workflow_id=str(getattr(store, "workflow_id", "")),
            revision=revision,
            replans=replans,
        ),
    )
    return {"plan": plan, "plan_revision": revision, "replans": replans, "route": None}


async def escalate_gate_node(
    state: OrchestratorState, store: OrchestrationStoreProtocol
) -> dict[str, Any]:
    """Retries and replans are exhausted with tasks still failing: hand the
    decision to a human. Approve → finish with partial results; reject → fail."""
    summaries = await store.task_summaries()
    failed = summaries.get("failed", [])
    approval_id = await store.ensure_escalation_approval(escalation_summary(failed))
    decision: Any = interrupt(
        {
            "action": ESCALATION_APPROVAL_ACTION,
            "approval_id": str(approval_id),
            "failed_tasks": failed,
        }
    )
    if not isinstance(decision, dict) or decision.get("decision") != "approved":
        return {
            "escalation_rejected": True,
            "failure_note": _decision_reason(decision) or "escalation rejected",
        }
    return {"failure_note": "completed after approved failure escalation"}


async def finish_node(
    state: OrchestratorState, store: OrchestrationStoreProtocol
) -> dict[str, Any]:
    """Aggregate outcomes into the final report artifact and complete the
    workflow (idempotent: re-execution after a crash rewrites the same rows)."""
    tasks = await store.load_tasks()
    usage = await store.workflow_usage()
    report = {
        "goal": state.get("goal", ""),
        "status": "completed",
        "note": state.get("failure_note"),
        "usage": usage,
        "tasks": [
            {
                "title": task.title,
                "agent": task.assigned_agent,
                "status": task.status,
                "attempt": task.attempt,
            }
            for task in tasks
        ],
    }
    failed = [task for task in tasks if task.status != "done"]
    summary = (
        f"Completed with {len(failed)} unresolved task(s)" if failed else "All tasks completed"
    )
    path = await store.write_final_report(report, summary=summary)
    await store.mark_completed()
    return {"failure_note": state.get("failure_note"), "route": None, "final_report": path}


def _decision_reason(decision: Any) -> str:
    if isinstance(decision, dict):
        reason = decision.get("reason")
        return str(reason) if reason else ""
    return ""


def _route_after_plan_gate(state: OrchestratorState) -> str:
    return END if state.get("plan_rejected") else EXECUTE_READY


def _route_after_evaluate(state: OrchestratorState) -> str:
    route = state.get("route") or ROUTE_EXECUTE
    return {
        ROUTE_EXECUTE: EXECUTE_READY,
        ROUTE_REPLAN: REPLAN,
        ROUTE_ESCALATE: ESCALATE_GATE,
        ROUTE_FINISH: FINISH,
    }.get(route, EXECUTE_READY)


def _route_after_escalate_gate(state: OrchestratorState) -> str:
    return END if state.get("escalation_rejected") else FINISH


def build_supervisor_graph(
    *,
    pm: ProjectManagerAgent,
    specialists: Callable[[str], ResearchAnalystAgent],
    store: OrchestrationStoreProtocol,
    budget: Any,
    call_sink_factory: Callable[[UUID], Any],
    max_parallel_tasks: int = 3,
    max_replans: int = 2,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
) -> CompiledStateGraph[OrchestratorState, None, OrchestratorState, OrchestratorState]:
    """Compile the supervisor graph with orchestration dependencies bound in.

    ``budget``/``call_sink_factory`` come from the runner (per-workflow token
    cap and per-agent-run llm_calls sink); ``specialists`` resolves the
    registry agent for a task's ``assigned_agent``.
    """
    graph = StateGraph(OrchestratorState)
    graph.add_node(PLAN, partial(plan_node, pm=pm, store=store))
    graph.add_node(PLAN_GATE, partial(plan_gate_node, store=store))
    graph.add_node(
        EXECUTE_READY,
        partial(
            execute_ready_node,
            store=store,
            specialists=specialists,
            max_parallel=max_parallel_tasks,
            budget=budget,
            call_sink_factory=call_sink_factory,
        ),
    )
    graph.add_node(
        EVALUATE, partial(evaluate_node, store=store, max_replans=max_replans)
    )
    graph.add_node(REPLAN, partial(replan_node, store=store, pm=pm))
    graph.add_node(ESCALATE_GATE, partial(escalate_gate_node, store=store))
    graph.add_node(FINISH, partial(finish_node, store=store))

    graph.add_edge(START, PLAN)
    graph.add_edge(PLAN, PLAN_GATE)
    graph.add_conditional_edges(
        PLAN_GATE, _route_after_plan_gate, {END: END, EXECUTE_READY: EXECUTE_READY}
    )
    graph.add_edge(EXECUTE_READY, EVALUATE)
    graph.add_conditional_edges(
        EVALUATE,
        _route_after_evaluate,
        {
            EXECUTE_READY: EXECUTE_READY,
            REPLAN: REPLAN,
            ESCALATE_GATE: ESCALATE_GATE,
            FINISH: FINISH,
        },
    )
    graph.add_edge(REPLAN, EXECUTE_READY)
    graph.add_conditional_edges(
        ESCALATE_GATE, _route_after_escalate_gate, {END: END, FINISH: FINISH}
    )
    graph.add_edge(FINISH, END)
    return graph.compile(checkpointer=checkpointer)


class ResumeDecision(TypedDict, total=False):
    """Shape of the value passed to ``Command(resume=...)`` (built by the
    runner from the decided approval row)."""

    decision: str
    reason: str | None


def resume_command(decision: dict[str, Any]) -> Command[Any]:
    return Command(resume=decision)


__all__ = [
    "ESCALATE_GATE",
    "EVALUATE",
    "EXECUTE_READY",
    "FINISH",
    "PLAN",
    "PLAN_GATE",
    "REPLAN",
    "ResumeDecision",
    "build_supervisor_graph",
    "resume_command",
]
