"""Workflow execution in the worker: lock → supervisor graph → events.

Responsibilities (docs/ARCHITECTURE.md §5):

1. Acquire the distributed lock ``lock:wf:{id}`` so exactly one worker
   executes a workflow at a time (checkpoint consistency), renewing it while
   the run lasts; reset tasks left ``running`` by a crashed attempt.
2. Claim a ``planning`` workflow or resume a ``running``/``waiting_approval``
   one after a worker restart.
3. Execute the LangGraph supervisor graph (plan → plan_gate → execute_ready
   → evaluate → replan/escalate → finish) with the Postgres checkpointer,
   streaming per-node events to the audit log + Redis channel. The Project
   Manager and every task agent run through TrackingGateways that share one
   per-workflow ``BudgetTracker`` (gateway-enforced token cap).
4. Map the terminal state to workflow outcomes: completed (finish node),
   cancelled (plan rejected), failed (escalation rejected, budget exceeded,
   or agent/infrastructure error — always with a report artifact).

On a killed worker the job is re-delivered (arq) or re-enqueued (resume API);
the graph then continues from its last checkpoint. A workflow parked on a
human approval (``waiting_approval`` with a pending approval row) is left
waiting by redeliveries — only a decided approval produces
``Command(resume=...)``.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any
from uuid import UUID, uuid4

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.types import Command

from app.agents.orchestrator.graph import build_supervisor_graph, resume_command
from app.agents.orchestrator.state import OrchestratorState
from app.agents.orchestrator.store import OrchestrationStore
from app.agents.project_manager.agent import ProjectManagerAgent
from app.agents.shared.errors import AgentConfigurationError, AgentError
from app.agents.shared.tracking import BudgetTracker, TrackingGateway
from app.core.config import get_settings
from app.core.logging import log_extra
from app.core.tracing import trace_id_for_workflow
from app.db.repositories.orchestration import OrchestrationRepository
from app.db.session import get_session_factory
from app.integrations import locks
from app.integrations.checkpoint import get_checkpointer
from app.integrations.events import EVENT_NODE_COMPLETED, EVENT_NODE_STARTED
from app.integrations.llm_gateway import (
    LLMAuthError,
    LLMBadRequestError,
    LLMConfigurationError,
    LLMModelUnavailableError,
    LLMResponseError,
)
from app.integrations.redis import get_redis
from app.services.emitter import WorkflowEventEmitter
from app.services.research import DbLlmCallSink

logger = logging.getLogger(__name__)

FINAL_STATUSES = ("completed", "failed", "cancelled")


class WorkflowNotFoundError(Exception):
    """The workflow row does not exist (stale job or bad id)."""


class StaleWorkflow(Exception):
    """Internal: a redelivered job hit an already-finished workflow."""


class WorkflowRunner:
    """One execution attempt of one workflow (runs in the worker)."""

    def __init__(self, workflow_id: UUID) -> None:
        self._workflow_id = workflow_id
        self._budget: BudgetTracker | None = None

    async def run(self, *, final_attempt: bool = True) -> None:
        """Execute under the workflow lock. ``final_attempt`` marks the last
        arq retry: only then is the workflow marked failed — earlier attempts
        leave it ``running`` so the next retry resumes from the checkpoint."""
        redis = get_redis()
        token = str(uuid4())
        if not await locks.acquire_workflow_lock(redis, self._workflow_id, token):
            logger.info(
                "workflow lock busy; skipping execution",
                extra=log_extra(workflow_id=str(self._workflow_id)),
            )
            return
        renewer = asyncio.create_task(self._renew_lock(redis, token))
        try:
            await self._claim_or_resume()
            await self._execute(final_attempt=final_attempt)
        except StaleWorkflow:
            return
        finally:
            renewer.cancel()
            try:
                await renewer
            except asyncio.CancelledError:
                pass
            released = await locks.release_workflow_lock(redis, self._workflow_id, token)
            if not released:
                logger.error(
                    "workflow lock was lost mid-run (lock TTL expired?)",
                    extra=log_extra(workflow_id=str(self._workflow_id)),
                )

    async def _renew_lock(self, redis: Any, token: str) -> None:
        while True:
            await asyncio.sleep(locks.renew_interval())
            renewed = await locks.renew_workflow_lock(redis, self._workflow_id, token)
            if not renewed:
                logger.error(
                    "workflow lock renewal failed; another worker may take over",
                    extra=log_extra(workflow_id=str(self._workflow_id)),
                )

    # -- phases -----------------------------------------------------------------

    async def _claim_or_resume(self) -> None:
        """Claim a planning workflow or note a resume; resets stale in-flight
        rows from a crashed attempt (safe under the workflow lock)."""
        factory = get_session_factory()
        async with factory() as session:
            repo = OrchestrationRepository(session)
            workflow = await repo.get_workflow(self._workflow_id)
            if workflow is None:
                raise WorkflowNotFoundError(f"workflow {self._workflow_id} does not exist")
            if workflow.status in FINAL_STATUSES:
                logger.info(
                    "workflow already finished; skipping redelivery",
                    extra=log_extra(workflow_id=str(self._workflow_id), status=workflow.status),
                )
                raise StaleWorkflow()
            await repo.reset_stale_running(self._workflow_id)
            from_status = workflow.status
            await repo.append_audit(
                self._workflow_id,
                "orchestrator",
                "workflow_resumed" if from_status != "planning" else "workflow_started",
                {"from_status": from_status},
            )
            # Claim planning workflows: execution is in progress. A workflow
            # parked on a human approval must STAY waiting_approval — decide()
            # refuses decisions against a non-waiting workflow, and a
            # redelivered job without a decision returns without resuming.
            if from_status == "planning":
                await repo.set_workflow_status(self._workflow_id, "running")
            await session.commit()
    async def _execute(self, *, final_attempt: bool) -> None:
        emitter = WorkflowEventEmitter(self._workflow_id)
        store = OrchestrationStore(self._workflow_id, emitter)
        try:
            settings = get_settings()
            agents = self._resolve_registry()
            self._budget = BudgetTracker(cap=await self._budget_cap())
            pm_agent = self._build_pm(agents["project_manager"])

            checkpointer: BaseCheckpointSaver[Any] = get_checkpointer()
            config: RunnableConfig = {
                "configurable": {"thread_id": str(self._workflow_id)},
                "recursion_limit": settings.graph_recursion_limit,
            }

            graph = build_supervisor_graph(
                pm=pm_agent,
                specialists=self._resolve_specialist,
                store=store,
                budget=self._budget,
                call_sink_factory=self._call_sink,
                max_parallel_tasks=settings.max_parallel_tasks,
                max_replans=settings.max_replans,
                max_revisions=settings.max_revisions,
                checkpointer=checkpointer,
            )

            snapshot = await graph.aget_state(config)
            if not snapshot.values and not snapshot.next:
                graph_input: OrchestratorState | Command[Any] | None = await self._initial_input()
            elif snapshot.interrupts:  # parked on an approval interrupt
                decision = await store.get_resume_decision(_interrupt_approval_id(snapshot))
                if decision is None:
                    logger.info(
                        "workflow waits for a human decision; nothing to execute",
                        extra=log_extra(workflow_id=str(self._workflow_id)),
                    )
                    return
                graph_input = resume_command(decision)
                # Resuming for real: execution is in progress again.
                await store.mark_running()
            else:
                graph_input = None  # continue from the last checkpoint (crash recovery)

            async for event in graph.astream_events(graph_input, config, version="v2"):
                metadata = event.get("metadata") or {}
                node = metadata.get("langgraph_node")
                if node is None:
                    continue  # root graph events, not node events
                if event["event"] == "on_chain_start":
                    await emitter.emit(EVENT_NODE_STARTED, {"node": node})
                elif event["event"] == "on_chain_end":
                    await emitter.emit(EVENT_NODE_COMPLETED, {"node": node})
            await self._settle(store, graph, config)
        except Exception as exc:
            # Missing agent registration is a permanent configuration block;
            # retrying the same job cannot fix it. Other transient failures are
            # kept resumable until arq reaches the final configured attempt.
            permanent_error = isinstance(
                exc,
                (
                    AgentConfigurationError,
                    LLMBadRequestError,
                    LLMAuthError,
                    LLMConfigurationError,
                    LLMModelUnavailableError,
                    LLMResponseError,
                ),
            )
            if (final_attempt or permanent_error) and not _is_cancellation(exc):
                try:
                    await store.mark_failed(f"{type(exc).__name__}: {exc}")
                except Exception:
                    logger.exception(
                        "failed to persist terminal workflow failure",
                        extra=log_extra(workflow_id=str(self._workflow_id)),
                    )
            raise

    # -- outcomes -----------------------------------------------------------------

    async def _settle(
        self,
        store: OrchestrationStore,
        graph: Any,
        config: RunnableConfig,
    ) -> None:
        """Map the graph's terminal state to the workflow outcome."""
        snapshot = await graph.aget_state(config)
        if snapshot.next:
            # Parked on an approval interrupt; ensure_plan_approval already
            # moved the workflow to waiting_approval.
            logger.info(
                "workflow waiting for approval",
                extra=log_extra(workflow_id=str(self._workflow_id)),
            )
            return
        values: dict[str, Any] = dict(snapshot.values or {})
        if values.get("plan_rejected"):
            await store.mark_cancelled(
                values.get("failure_note") or "plan rejected by reviewer"
            )
            return
        if values.get("escalation_rejected"):
            await store.mark_failed(
                values.get("failure_note") or "failure escalation rejected by reviewer"
            )
            return
        # finish_node already marked the workflow completed; defensive no-op
        # when the mark was lost to a crash between commit and checkpoint.
        if await self._workflow_status() != "completed":
            await store.mark_completed()

    async def _workflow_status(self) -> str:
        async with get_session_factory()() as session:
            workflow = await OrchestrationRepository(session).get_workflow(self._workflow_id)
        return workflow.status if workflow else "unknown"

    async def _budget_cap(self) -> int:
        async with get_session_factory()() as session:
            workflow = await OrchestrationRepository(session).get_workflow(self._workflow_id)
        budget = (workflow.budget if workflow else {}) or {}
        return int(budget.get("max_tokens") or get_settings().workflow_max_total_tokens)

    async def _initial_input(self) -> OrchestratorState:
        async with get_session_factory()() as session:
            workflow = await OrchestrationRepository(session).get_workflow(self._workflow_id)
        if workflow is None:
            raise WorkflowNotFoundError(f"workflow {self._workflow_id} does not exist")
        return OrchestratorState(
            goal=workflow.inputs.get("question") or workflow.goal,
            context=workflow.inputs.get("context", ""),
        )

    # -- wiring ----------------------------------------------------------------------

    def _resolve_registry(self) -> dict[str, Any]:
        from app.agents.shared.registry import get_agent_registry

        registry = get_agent_registry()
        # Only the agents wired into this runner are required up front; the
        # remaining specialists are resolved per task by _resolve_specialist,
        # which reports the exact missing agent when a plan assigns it.
        missing = [
            name
            for name in ("project_manager", "research_analyst")
            if name not in registry.names()
        ]
        if missing:
            raise AgentConfigurationError(
                "Required workflow agents are unavailable: "
                f"{missing}. Configure the selected LLM provider API key "
                "in the backend environment, then restart the API and worker."
            )
        return {
            "project_manager": registry.get("project_manager"),
            "research_analyst": registry.get("research_analyst"),
        }

    def _build_pm(self, base: Any) -> ProjectManagerAgent:
        """PM calls flow through a tracking gateway attributed to the workflow
        (no agent run exists during planning) and charge the shared budget."""
        tracking = TrackingGateway(
            base.gateway,
            self._call_sink(None),
            budget=self._budget,
            trace_id=trace_id_for_workflow(self._workflow_id),
        )
        return ProjectManagerAgent(tracking, model=base.model, temperature=base.temperature)

    def _call_sink(self, agent_run_id: UUID | None) -> DbLlmCallSink:
        return DbLlmCallSink(
            agent_run_id, get_session_factory(), workflow_id=self._workflow_id
        )

    def _resolve_specialist(self, assigned_agent: str) -> Any:
        from app.agents.shared.registry import UnknownAgentError, get_agent_registry

        try:
            return get_agent_registry().get(assigned_agent)
        except UnknownAgentError as exc:
            raise AgentError(
                f"plan assigns agent {assigned_agent!r} which is not registered"
            ) from exc


def _interrupt_approval_id(snapshot: Any) -> str | None:
    """The approval id carried by the parked interrupt payload (gate nodes put
    it there), so the resume decision is matched to the gate actually waiting."""
    for item in getattr(snapshot, "interrupts", ()) or ():
        value = getattr(item, "value", None)
        if isinstance(value, dict) and value.get("approval_id"):
            return str(value["approval_id"])
    return None


def _is_cancellation(exc: Exception) -> bool:
    # CancelledError subclasses BaseException in 3.12, but mid-graph it can be
    # wrapped; treat any BaseException-derived CancelledError chain as a kill.
    seen: set[type] = set()
    current: BaseException | None = exc
    while current is not None and type(current) not in seen:
        seen.add(type(current))
        if isinstance(current, asyncio.CancelledError):
            return True
        current = current.__cause__ or current.__context__
    return False
