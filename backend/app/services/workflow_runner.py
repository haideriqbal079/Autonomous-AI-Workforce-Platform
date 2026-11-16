"""Workflow execution in the worker: lock → checkpointed graph → events.

This is the async counterpart of ``ResearchService.run_research`` (the
synchronous Phase 1 slice). Responsibilities:

1. Acquire the distributed lock ``lock:wf:{id}`` so exactly one worker
   executes a workflow at a time (checkpoint consistency), renewing it while
   the run lasts.
2. Claim a ``planning`` workflow (create the agent_run row, set statuses) or
   resume a ``running`` one after a worker restart.
3. Execute the LangGraph research graph with the Postgres checkpointer and a
   TrackingGateway, streaming per-node start/complete events to the audit log
   + Redis channel.
4. Persist the report artifact, finish the chain, publish the terminal event.

On a killed worker the job is re-delivered (arq) or re-enqueued (resume API);
the graph then continues from its last checkpoint with a ``None`` input.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any
from uuid import UUID, uuid4

from langchain_core.runnables import RunnableConfig
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.research_analyst.agent import ResearchAnalystAgent
from app.agents.research_analyst.graph import ResearchState, build_research_graph
from app.agents.research_analyst.schemas import ResearchReport
from app.agents.shared.errors import AgentError
from app.agents.shared.tracking import TrackingGateway
from app.core.logging import log_extra
from app.db.models import AgentRun, Task, Workflow
from app.db.repositories.research import ResearchRunRepository
from app.db.session import get_session_factory
from app.integrations import locks
from app.integrations.checkpoint import get_checkpointer
from app.integrations.events import (
    EVENT_NODE_COMPLETED,
    EVENT_NODE_STARTED,
    EVENT_WORKFLOW_COMPLETED,
    EVENT_WORKFLOW_FAILED,
    publish_event,
)
from app.integrations.redis import get_redis
from app.schemas.research import usage_from_records
from app.services.artifacts import write_report_file
from app.services.research import DbLlmCallSink

logger = logging.getLogger(__name__)

FINAL_STATUSES = ("completed", "failed", "cancelled")


class WorkflowNotFoundError(Exception):
    """The workflow row does not exist (stale job or bad id)."""


class StaleWorkflow(Exception):
    """Internal: a redelivered job hit an already-finished workflow."""


class WorkflowEventEmitter:
    """Writes each event to audit_log (one short tx) and publishes to Redis.

    ``emit`` persists first; ``publish_audit`` forwards an audit row that was
    already persisted as part of a larger transaction (e.g. finish_run), so
    replay and live messages always carry the same id.
    """

    def __init__(self, workflow_id: UUID, actor: str = "orchestrator") -> None:
        self._workflow_id = workflow_id
        self._actor = actor

    async def emit(self, event_type: str, payload: dict[str, Any]) -> None:
        factory = get_session_factory()
        async with factory() as session:
            audit = await ResearchRunRepository(session).append_audit(
                self._workflow_id, self._actor, event_type, payload
            )
            await session.commit()
        await publish_event(
            get_redis(),
            self._workflow_id,
            event_type,
            payload,
            audit_id=audit.id,
            created_at=audit.created_at.isoformat(),
        )

    async def publish_audit(self, event_type: str, payload: dict[str, Any], audit: Any) -> None:
        await publish_event(
            get_redis(),
            self._workflow_id,
            event_type,
            payload,
            audit_id=audit.id,
            created_at=audit.created_at.isoformat(),
        )


class WorkflowRunner:
    """One execution attempt of one research workflow (runs in the worker)."""

    def __init__(self, workflow_id: UUID) -> None:
        self._workflow_id = workflow_id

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

    # -- phases ------------------------------------------------------------

    async def _claim_or_resume(self) -> None:
        """Claim a planning workflow (creating its agent_run) or confirm a
        running one resumes; writes the workflow_started/resumed audit row."""
        factory = get_session_factory()
        async with factory() as session:
            repo = ResearchRunRepository(session)
            workflow = await repo.get_workflow(self._workflow_id)
            if workflow is None:
                raise WorkflowNotFoundError(f"workflow {self._workflow_id} does not exist")
            if workflow.status in FINAL_STATUSES:
                logger.info(
                    "workflow already finished; skipping redelivery",
                    extra=log_extra(workflow_id=str(self._workflow_id), status=workflow.status),
                )
                raise StaleWorkflow()
            task = await repo.get_first_task(self._workflow_id)
            if task is None:
                raise AgentError(f"workflow {self._workflow_id} has no task")
            agent_run = await repo.get_running_agent_run(self._workflow_id)
            resumed = agent_run is not None
            if agent_run is None:
                await repo.create_agent_run(task.id)
                await repo.set_workflow_status(self._workflow_id, "running")
                await repo.set_task_status(task.id, "running")
            await repo.append_audit(
                self._workflow_id,
                "orchestrator",
                "workflow_resumed" if resumed else "workflow_started",
                {"task_id": str(task.id)},
            )
            await session.commit()

    async def _execute(self, *, final_attempt: bool) -> None:
        factory = get_session_factory()
        started = time.perf_counter()

        async with factory() as session:
            repo = ResearchRunRepository(session)
            workflow = await repo.get_workflow(self._workflow_id)
            task = await repo.get_first_task(self._workflow_id)
            agent_run = await repo.get_running_agent_run(self._workflow_id)
            if workflow is None or task is None or agent_run is None:
                raise AgentError("workflow chain rows disappeared before execution")
            agent_run_id = agent_run.id

        base_agent = self._resolve_agent()
        tracking = TrackingGateway(base_agent.gateway, DbLlmCallSink(agent_run_id, factory))
        run_agent = ResearchAnalystAgent(
            tracking, model=base_agent.model, temperature=base_agent.temperature
        )

        checkpointer = get_checkpointer()
        config: RunnableConfig = {"configurable": {"thread_id": str(self._workflow_id)}}
        has_checkpoint = await checkpointer.aget_tuple(config) is not None
        graph_input: ResearchState | None = (
            None
            if has_checkpoint
            else {
                "question": workflow.inputs.get("question") or workflow.goal,
                "supplied_context": workflow.inputs.get("context", ""),
            }
        )

        graph = build_research_graph(run_agent, checkpointer=checkpointer)
        emitter = WorkflowEventEmitter(self._workflow_id)

        try:
            async for event in graph.astream_events(graph_input, config, version="v2"):
                metadata = event.get("metadata") or {}
                node = metadata.get("langgraph_node")
                if node is None:
                    continue  # root graph events, not node events
                if event["event"] == "on_chain_start":
                    await emitter.emit(EVENT_NODE_STARTED, {"node": node})
                elif event["event"] == "on_chain_end":
                    await emitter.emit(EVENT_NODE_COMPLETED, {"node": node})
            state = await graph.aget_state(config)
            report = state.values.get("report")
            if report is None:
                raise AgentError("research graph finished without a report")
        except Exception as exc:
            # asyncio.CancelledError (job timeout / kill) also lands here in
            # modern Python only via BaseException — it is NOT caught, so a
            # killed run stays ``running`` and resumes from its checkpoint.
            if final_attempt and not _is_cancellation(exc):
                await self._mark_failed(emitter, agent_run_id, str(exc), started)
            raise
        await self._mark_completed(
            emitter, agent_run_id, task, workflow, report, tracking.calls, started
        )

    # -- outcomes ----------------------------------------------------------

    async def _mark_completed(
        self,
        emitter: WorkflowEventEmitter,
        agent_run_id: UUID,
        task: Task,
        workflow: Workflow,
        report: ResearchReport,
        call_records: list[Any],
        started: float,
    ) -> None:
        duration_ms = int((time.perf_counter() - started) * 1000)
        artifact_path = write_report_file(agent_run_id, report)
        usage = usage_from_records(call_records)

        factory = get_session_factory()
        async with factory() as session:
            repo = ResearchRunRepository(session)
            agent_run = await session.get(AgentRun, agent_run_id)
            if agent_run is None:
                raise AgentError(f"agent run {agent_run_id} disappeared mid-flight")
            audit = await repo.finish_run(
                agent_run=agent_run,
                task=task,
                workflow=workflow,
                success=True,
                token_usage={
                    "llm_calls": usage.calls,
                    "prompt_tokens": usage.prompt_tokens,
                    "completion_tokens": usage.completion_tokens,
                    "total_tokens": usage.total_tokens,
                },
                audit_payload={"duration_ms": duration_ms},
            )
            await session.commit()
        await emitter.publish_audit(
            EVENT_WORKFLOW_COMPLETED,
            {"duration_ms": duration_ms, "artifact_path": artifact_path},
            audit,
        )
        logger.info(
            "research workflow completed",
            extra=log_extra(
                workflow_id=str(self._workflow_id),
                agent_run_id=str(agent_run_id),
                duration_ms=duration_ms,
                total_tokens=usage.total_tokens,
            ),
        )

    async def _mark_failed(
        self, emitter: WorkflowEventEmitter, agent_run_id: UUID, error: str, started: float
    ) -> None:
        factory = get_session_factory()
        duration_ms = int((time.perf_counter() - started) * 1000)
        try:
            async with factory() as session:
                repo = ResearchRunRepository(session)
                agent_run, task, workflow = await _load_chain(session, agent_run_id)
                await repo.finish_run(
                    agent_run=agent_run,
                    task=task,
                    workflow=workflow,
                    success=False,
                    error=error,
                    audit_payload={"duration_ms": duration_ms},
                )
                await session.commit()
        except Exception:
            logger.exception(
                "could not mark workflow failed",
                extra=log_extra(workflow_id=str(self._workflow_id)),
            )
            return
        await emitter.emit(
            EVENT_WORKFLOW_FAILED,
            {"error": error[:2000], "duration_ms": duration_ms},
        )

    def _resolve_agent(self) -> ResearchAnalystAgent:
        from app.agents.shared.registry import get_agent_registry

        agent = get_agent_registry().get("research_analyst")
        if not isinstance(agent, ResearchAnalystAgent):
            raise AgentError("registered 'research_analyst' is not a ResearchAnalystAgent")
        return agent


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


async def _load_chain(session: AsyncSession, agent_run_id: UUID) -> tuple[AgentRun, Task, Workflow]:
    agent_run = await session.get(AgentRun, agent_run_id)
    if agent_run is None:
        raise AgentError(f"agent run {agent_run_id} disappeared mid-flight")
    task = await session.get(Task, agent_run.task_id)
    if task is None:
        raise AgentError(f"task {agent_run.task_id} disappeared mid-flight")
    workflow = await session.get(Workflow, task.workflow_id)
    if workflow is None:
        raise AgentError("run chain rows disappeared mid-flight")
    return agent_run, task, workflow
