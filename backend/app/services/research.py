"""Research service: owns the full run lifecycle.

Flow (synchronous Phase 1 slice; arq execution is the next roadmap step):

1. Validate the project, create the audit chain (workflow → task → agent_run)
   in one short transaction.
2. Execute the LangGraph research graph with a TrackingGateway so every LLM
   call lands in ``llm_calls`` through its own short transaction (crash-safe).
3. Persist the report as an artifact, set final statuses, write audit rows.
4. On failure, mark the chain failed and re-raise for API error mapping.

Secrets and prompts are never logged or stored; errors carry provider messages
only.
"""

from __future__ import annotations

import logging
import time
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.research_analyst.agent import ResearchAnalystAgent
from app.agents.research_analyst.graph import build_research_graph
from app.agents.research_analyst.schemas import ResearchReport
from app.agents.shared.errors import AgentError
from app.agents.shared.tracking import LlmCallRecord, TrackingGateway
from app.core.logging import log_extra
from app.core.permissions import Principal, can_access_owned
from app.core.tracing import trace_id_for_workflow
from app.db.models import AgentRun, Task, Workflow
from app.db.repositories.projects import ProjectRepository
from app.db.repositories.research import ResearchRunRepository
from app.db.session import get_session_factory
from app.integrations.llm_gateway import LLMError
from app.schemas.research import LlmUsage, ResearchRequest, ResearchResult, usage_from_records
from app.services.artifacts import write_report_file

logger = logging.getLogger(__name__)


class ProjectNotFoundError(Exception):
    """The referenced project does not exist."""


class DbLlmCallSink:
    """Writes each tracking record in its own short transaction (crash-safe).

    Attribution: ``agent_run_id`` for task-scoped agents, ``workflow_id`` for
    every call (planning-time calls have no agent run yet) — so per-workflow
    cost accounting covers all LLM spend.
    """

    def __init__(
        self,
        agent_run_id: UUID | None,
        factory: async_sessionmaker[AsyncSession],
        *,
        workflow_id: UUID | None = None,
    ) -> None:
        self._agent_run_id = agent_run_id
        self._workflow_id = workflow_id
        self._factory = factory

    async def record(self, record: LlmCallRecord) -> None:
        async with self._factory() as session:
            await ResearchRunRepository(session).record_llm_call(
                self._agent_run_id, record, workflow_id=self._workflow_id
            )
            await session.commit()


class ResearchService:
    def __init__(self, agent: ResearchAnalystAgent | None = None) -> None:
        self._agent = agent

    async def run_research(
        self, data: ResearchRequest, *, principal: Principal | None = None
    ) -> ResearchResult:
        # Resolve the agent first: a missing/invalid gateway configuration is a
        # request-time error and must not create orphan DB run chains.
        base_agent = self._resolve_agent()
        factory = get_session_factory()
        workflow, task, agent_run = await self._create_run_chain(factory, data, principal)
        run_id = agent_run.id
        tracking = TrackingGateway(
            base_agent.gateway,
            DbLlmCallSink(run_id, factory, workflow_id=workflow.id),
            trace_id=trace_id_for_workflow(workflow.id),
        )
        # Same agent wiring, but every call now flows through tracking.
        run_agent = ResearchAnalystAgent(
            tracking, model=base_agent.model, temperature=base_agent.temperature
        )

        started = time.perf_counter()
        try:
            graph = build_research_graph(run_agent)
            final_state = await graph.ainvoke(
                {"question": data.question, "supplied_context": data.context}
            )
            report = final_state["report"]
        except (LLMError, AgentError) as exc:
            duration_ms = int((time.perf_counter() - started) * 1000)
            await self._mark_failed(factory, run_id, error=str(exc), duration_ms=duration_ms)
            raise
        duration_ms = int((time.perf_counter() - started) * 1000)

        usage = self._usage_from(tracking.calls)
        artifact_path = write_report_file(run_id, report)
        await self._mark_completed(
            factory,
            run_id,
            artifact_path=artifact_path,
            report=report,
            usage=usage,
            duration_ms=duration_ms,
        )
        logger.info(
            "research completed",
            extra=log_extra(
                workflow_id=str(workflow.id),
                agent_run_id=str(run_id),
                duration_ms=duration_ms,
                total_tokens=usage.total_tokens,
            ),
        )
        return ResearchResult(
            workflow_id=workflow.id,
            task_id=task.id,
            agent_run_id=run_id,
            report=report,
            usage=usage,
            duration_ms=duration_ms,
        )

    def _resolve_agent(self) -> ResearchAnalystAgent:
        if self._agent is not None:
            return self._agent
        from app.agents.shared.registry import get_agent_registry

        agent = get_agent_registry().get("research_analyst")
        if not isinstance(agent, ResearchAnalystAgent):
            raise AgentError("registered 'research_analyst' is not a ResearchAnalystAgent")
        return agent

    async def _create_run_chain(
        self,
        factory: async_sessionmaker[AsyncSession],
        data: ResearchRequest,
        principal: Principal | None = None,
    ) -> tuple[Workflow, Task, AgentRun]:
        async with factory() as session:
            project = await ProjectRepository(session).get(data.project_id)
            # Missing and unauthorized are indistinguishable (no existence leak).
            if project is None or not can_access_owned(principal, project.owner_id):
                raise ProjectNotFoundError(f"project {data.project_id} not found")
            repo = ResearchRunRepository(session)
            workflow = await repo.create_workflow(project.id, data.question)
            task = await repo.create_task(workflow.id, data.question)
            agent_run = await repo.create_agent_run(task.id)
            await session.commit()
            return workflow, task, agent_run

    def _usage_from(self, records: list[LlmCallRecord]) -> LlmUsage:
        """Aggregate usage from successful calls; failures contribute zero tokens."""
        return usage_from_records(records)

    async def _mark_completed(
        self,
        factory: async_sessionmaker[AsyncSession],
        run_id: UUID,
        *,
        artifact_path: str,
        report: ResearchReport,
        usage: LlmUsage,
        duration_ms: int,
    ) -> None:
        async with factory() as session:
            repo = ResearchRunRepository(session)
            agent_run, task, workflow = await self._load_chain(session, run_id)
            await repo.create_report_artifact(workflow.id, task.id, artifact_path, report.summary)
            await repo.finish_run(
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

    async def _mark_failed(
        self,
        factory: async_sessionmaker[AsyncSession],
        run_id: UUID,
        *,
        error: str,
        duration_ms: int,
    ) -> None:
        async with factory() as session:
            repo = ResearchRunRepository(session)
            agent_run, task, workflow = await self._load_chain(session, run_id)
            await repo.finish_run(
                agent_run=agent_run,
                task=task,
                workflow=workflow,
                success=False,
                error=error,
                audit_payload={"duration_ms": duration_ms, "error_class": type(error).__name__},
            )
            await session.commit()

    @staticmethod
    async def _load_chain(session: AsyncSession, run_id: UUID) -> tuple[AgentRun, Task, Workflow]:
        agent_run = await session.get(AgentRun, run_id)
        if agent_run is None:
            raise AgentError(f"agent run {run_id} disappeared mid-flight")
        task = await session.get(Task, agent_run.task_id)
        if task is None:
            raise AgentError(f"task {agent_run.task_id} disappeared mid-flight")
        workflow = await session.get(Workflow, task.workflow_id)
        if workflow is None:
            raise AgentError("run chain rows disappeared mid-flight")
        return agent_run, task, workflow
