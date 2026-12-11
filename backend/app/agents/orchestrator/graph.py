"""LangGraph supervisor graph (docs/ARCHITECTURE.md §5).

    plan → plan_gate → execute_ready → check_gates → evaluate
                                              ▲        ├→ execute_ready (next wave,
                                              │        │   incl. gate revisions)
                                              │        ├→ replan → execute_ready
                                              │        ├→ escalate_gate ─┬→ finish
                                              │        │                  └→ END
                                              │        └→ finish → END
                                              └───────────────────────────┘

One node per orchestration step; specialist agents are invoked inside
``execute_ready`` with bounded parallelism. ``check_gates`` enforces the
mandatory Code Reviewer and QA gates per implementation (docs/ARCHITECTURE.md
§5): it reopens an implementation plus its gate tasks for a bounded revision,
marks a gate as blocked (escalation) when it cannot be satisfied, or records
that both gates passed for the current implementation attempt.

The two human gates (plan approval, failure/blocked escalation) call LangGraph
``interrupt()``; every node transition is checkpointed (thread = workflow id)
so a killed worker resumes from the last good state and an interrupt waits for
the approvals API.

Resume contract: nodes containing ``interrupt()`` re-execute on resume, so
every store side effect before the interrupt is idempotent (plan revision /
pending approval existence keys; task reopens only act on non-pending rows).
Gate state is recomputed from the database on every pass, so a resumed run never
trusts a stale checkpoint snapshot.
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

from app.agents.orchestrator.gates import (
    GATE_BLOCKED,
    GATE_PASSED,
    GATE_REVISION,
    IMPLEMENTATION_AGENT,
    blocked_gates,
    evaluate_gates,
    feedback_for,
    held_tasks,
    unsatisfied_gates,
)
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
from app.agents.shared.base import BaseAgent
from app.agents.shared.tasks import DatasetView, TaskArtifactView, TaskContext
from app.core.logging import log_extra
from app.core.tracing import trace_id_for_workflow
from app.integrations.events import (
    EVENT_GATE_BLOCKED,
    EVENT_GATE_PASSED,
    EVENT_REVISION_REQUESTED,
)

logger = logging.getLogger(__name__)

ROUTE_EXECUTE = "execute"
ROUTE_REPLAN = "replan"
ROUTE_ESCALATE = "escalate"
ROUTE_FINISH = "finish"

PLAN_GATE = "plan_gate"
EXECUTE_READY = "execute_ready"
CHECK_GATES = "check_gates"
EVALUATE = "evaluate"
REPLAN = "replan"
ESCALATE_GATE = "escalate_gate"
FINISH = "finish"

SpecialistResolver = Callable[[str], BaseAgent]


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
    plan = await pm.plan(
        state["goal"],
        state.get("context", ""),
        datasets=await store.datasets(),
    )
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
    await store.mark_running()
    return {}


async def execute_ready_node(
    state: OrchestratorState,
    store: OrchestrationStoreProtocol,
    specialists: SpecialistResolver,
    max_parallel: int,
    max_revisions: int,
    budget: Any,
    call_sink_factory: Callable[[UUID], Any],
) -> dict[str, Any]:
    """Dispatch every dependency-satisfied pending task (bounded parallelism).

    Gate-aware dispatch (docs/ARCHITECTURE.md §5): the gate state is read from
    the database, and tasks are withheld while a mandatory gap is open — a QA
    task never runs before its implementation's review passes, and no task
    consumes an implementation until both gates pass. A re-dispatched
    implementation carries the bounded findings that triggered the revision and
    its own latest outputs, so it revises the current work instead of starting
    over.

    The task's ``assigned_agent`` resolves through the registry; the agent's
    gateway is wrapped in a TrackingGateway (per-attempt llm_calls sink +
    shared budget) via ``with_tracking`` and the attempt runs through the
    agent's ``execute_task`` → TaskOutcome. The store persists the outcome's
    artifacts generically. DB status is the idempotency key: re-executed
    nodes (worker crash mid-wave) never redo completed tasks.
    """
    from app.agents.shared.tracking import TrackingGateway

    tasks = await store.load_tasks()
    snapshot = await store.gate_snapshot()
    gates = evaluate_gates(tasks, snapshot, revision_limit=max_revisions)
    holds = held_tasks(tasks, gates)
    ready = [task for task in ready_tasks(tasks) if task.id not in holds]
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
                # Artifacts travel by reference plus a bounded inline payload:
                # specialists that must inspect real content (code review, QA)
                # get it; everyone else keeps paying only for summaries.
                artifacts = await store.input_artifacts(task.id)
                revision, feedback, prior_artifacts = await _revision_context(
                    store, tasks, snapshot, task
                )
                tracking = TrackingGateway(
                    agent.gateway,
                    call_sink_factory(agent_run_id),
                    budget=budget,
                    trace_id=trace_id_for_workflow(store.workflow_id),
                )
                task_datasets: list[DatasetView] = (
                    [
                        DatasetView(
                            id=str(dataset.get("id") or ""),
                            name=str(dataset.get("name") or ""),
                            path=str(dataset.get("path") or ""),
                        )
                        for dataset in await store.datasets()
                    ]
                    if task.assigned_agent == "data_analyst"
                    else []
                )
                outcome = await agent.with_tracking(tracking).execute_task(
                    task,
                    TaskContext(
                        instruction=_instruction_for(task),
                        supplied_context=supplied_context,
                        artifacts=artifacts,
                        revision=revision,
                        feedback=feedback,
                        prior_artifacts=prior_artifacts,
                        datasets=task_datasets,
                        workflow_id=str(store.workflow_id),
                        task_id=str(task.id),
                        agent_run_id=str(agent_run_id),
                    ),
                )
                await store.complete_task(
                    task.id,
                    agent_run_id,
                    agent=agent.name,
                    outcome=outcome,
                    usage=_usage_dict(tracking),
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
            workflow_id=str(getattr(store, "workflow_id", "")),
            tasks=len(ready),
            held=len(holds),
        ),
    )
    return {}


async def _revision_context(
    store: OrchestrationStoreProtocol,
    tasks: list[TaskView],
    snapshot: Any,
    task: TaskView,
) -> tuple[int, list[dict[str, Any]], list[TaskArtifactView]]:
    """Bounded revision context for a re-dispatched implementation.

    Only gate-driven revisions get it: the findings are re-derived from the
    gate tasks' current artifacts at dispatch time (never from checkpoint
    state), so a resumed run hands the Software Engineer the same feedback.
    Ordinary failure retries carry no review/QA verdict and start fresh.
    """
    if task.assigned_agent != IMPLEMENTATION_AGENT:
        return 0, [], []
    feedback = feedback_for(tasks, snapshot, task.id)
    if not feedback:
        return 0, [], []
    completed = int(snapshot.implementation_attempts.get(str(task.id), 0))
    prior = await store.previous_outputs(task.id)
    return max(1, completed), feedback, prior


def _usage_dict(tracking: Any) -> dict[str, Any]:
    usage: dict[str, Any] = {
        "calls": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "cost_usd": 0.0,
    }
    for call in tracking.calls:
        if call.status != "success":
            continue
        usage["calls"] += 1
        usage["prompt_tokens"] += call.prompt_tokens
        usage["completion_tokens"] += call.completion_tokens
        usage["total_tokens"] += call.total_tokens
        usage["cost_usd"] += float(call.cost_usd or 0.0)
    return usage


async def check_gates_node(
    state: OrchestratorState,
    store: OrchestrationStoreProtocol,
    max_revisions: int,
) -> dict[str, Any]:
    """Enforce the mandatory review/QA gates after every execution wave.

    Gate state is recomputed from the database (task rows + the review/QA
    verdict artifacts of their **current** attempts) rather than trusted from
    checkpoint state, so a resumed worker sees exactly what was persisted.

    Actions, per implementation:

    - ``revision`` → reopen the implementation and its review/QA tasks; the
      next wave re-implements, re-reviews and re-tests the current work.
      Reopening is idempotent (non-pending rows only), so a re-executed node
      after a crash does not disturb a revision already in flight.
    - ``blocked`` → record the transition; ``evaluate`` routes to the human
      escalation gate (never a silent success, never an ordinary retry).
    - ``passed`` → record the transition once (both verdicts cover the current
      implementation attempt).
    """
    tasks = await store.load_tasks()
    snapshot = await store.gate_snapshot()
    gates = evaluate_gates(tasks, snapshot, revision_limit=max_revisions)
    previous = state.get("gates") or {}
    gate_state: dict[str, dict[str, Any]] = {}
    blocked = False
    for gate in gates:
        key = str(gate.implementation.id)
        projection = gate.to_state()
        gate_state[key] = projection
        before = previous.get(key, {}).get("state")
        if gate.state == GATE_REVISION:
            await store.reopen_for_revision(
                [gate.implementation.id, *sorted(gate.gate_task_ids(), key=str)]
            )
            if before != GATE_REVISION:
                await store.record_gate_event(EVENT_REVISION_REQUESTED, projection)
        elif gate.state == GATE_BLOCKED:
            blocked = True
            if before != GATE_BLOCKED:
                await store.record_gate_event(EVENT_GATE_BLOCKED, projection)
        elif gate.state == GATE_PASSED and before != GATE_PASSED:
            await store.record_gate_event(EVENT_GATE_PASSED, projection)
    return {"gates": gate_state, "gates_blocked": blocked}


async def evaluate_node(
    state: OrchestratorState,
    store: OrchestrationStoreProtocol,
    max_replans: int,
) -> dict[str, Any]:
    """Decide the next step from DB task statuses (source of truth)."""
    tasks = await store.load_tasks()
    if state.get("gates_blocked"):
        # A mandatory gate cannot be satisfied automatically (missing or
        # unusable verdict, failed gate task, QA blocked, revision budget
        # exhausted): a human decides, exactly like exhausted retries.
        route = ROUTE_ESCALATE
    elif all_done(tasks):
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
        datasets=await store.datasets(),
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
    """Automatic progress is exhausted (terminal failures, a blocked mandatory
    gate, or the revision limit): hand the decision to a human.

    Approve → finish with partial results, explicitly marked as unverified when
    a mandatory gate never passed; reject → fail. ``blocked`` gates are never
    converted into a code revision or a successful delivery here.
    """
    summaries = await store.task_summaries()
    failed = summaries.get("failed", [])
    blocked = blocked_gates(state.get("gates"))
    approval_id = await store.ensure_escalation_approval(
        escalation_summary(failed, blocked)
    )
    decision: Any = interrupt(
        {
            "action": ESCALATION_APPROVAL_ACTION,
            "approval_id": str(approval_id),
            "failed_tasks": failed,
            "blocked_gates": blocked,
        }
    )
    if not isinstance(decision, dict) or decision.get("decision") != "approved":
        note = _decision_reason(decision) or "escalation rejected"
        # Fail the workflow at the point of rejection (not only in the runner's
        # settle step) so every caller observes the terminal outcome; the
        # production store's mark_failed is idempotent for the settle fallback.
        await store.mark_failed(note)
        return {
            "escalation_rejected": True,
            "failure_note": note,
        }
    return {"failure_note": "completed after approved failure escalation"}


async def finish_node(
    state: OrchestratorState,
    store: OrchestrationStoreProtocol,
    max_revisions: int,
) -> dict[str, Any]:
    """Aggregate outcomes into the final report artifact and complete the
    workflow (idempotent: re-execution after a crash rewrites the same rows).

    Delivery is only reported as verified when every mandatory review/QA gate
    passed for the current implementation (recomputed from the database, not
    trusted from the checkpoint). Otherwise the report says
    ``completed_unverified`` — an approved escalation never disguises missing
    verification as success.
    """
    tasks = await store.load_tasks()
    snapshot = await store.gate_snapshot()
    gates = evaluate_gates(tasks, snapshot, revision_limit=max_revisions)
    gate_state = {str(gate.implementation.id): gate.to_state() for gate in gates}
    unsatisfied = unsatisfied_gates(gate_state)
    verified = not unsatisfied
    usage = await store.workflow_usage()
    report = {
        "goal": state.get("goal", ""),
        "status": "completed" if verified else "completed_unverified",
        "note": state.get("failure_note"),
        "delivery": {
            "verified": verified,
            "gates": list(gate_state.values()),
        },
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
    if failed:
        summary = f"Completed with {len(failed)} unresolved task(s)"
    elif not verified:
        summary = (
            "Completed without verified delivery: "
            f"{len(unsatisfied)} mandatory gate(s) did not pass"
        )
    else:
        summary = "All tasks completed"
    path = await store.write_final_report(report, summary=summary)
    await store.mark_completed()
    return {
        "failure_note": state.get("failure_note"),
        "route": None,
        "gates": gate_state,
        "final_report": path,
    }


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
    specialists: SpecialistResolver,
    store: OrchestrationStoreProtocol,
    budget: Any,
    call_sink_factory: Callable[[UUID], Any],
    max_parallel_tasks: int = 3,
    max_replans: int = 2,
    max_revisions: int = 2,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
) -> CompiledStateGraph[OrchestratorState, None, OrchestratorState, OrchestratorState]:
    """Compile the supervisor graph with orchestration dependencies bound in.

    ``budget``/``call_sink_factory`` come from the runner (per-workflow token
    cap and per-agent-run llm_calls sink); ``specialists`` resolves the
    registry agent for a task's ``assigned_agent``. ``max_revisions`` bounds
    gate-driven revisions of an implementation (initial implementation plus at
    most that many revised attempts) before a human is asked.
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
            max_revisions=max_revisions,
            budget=budget,
            call_sink_factory=call_sink_factory,
        ),
    )
    graph.add_node(
        CHECK_GATES, partial(check_gates_node, store=store, max_revisions=max_revisions)
    )
    graph.add_node(
        EVALUATE, partial(evaluate_node, store=store, max_replans=max_replans)
    )
    graph.add_node(REPLAN, partial(replan_node, store=store, pm=pm))
    graph.add_node(ESCALATE_GATE, partial(escalate_gate_node, store=store))
    graph.add_node(FINISH, partial(finish_node, store=store, max_revisions=max_revisions))

    graph.add_edge(START, PLAN)
    graph.add_edge(PLAN, PLAN_GATE)
    graph.add_conditional_edges(
        PLAN_GATE, _route_after_plan_gate, {END: END, EXECUTE_READY: EXECUTE_READY}
    )
    graph.add_edge(EXECUTE_READY, CHECK_GATES)
    graph.add_edge(CHECK_GATES, EVALUATE)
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
    "CHECK_GATES",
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
