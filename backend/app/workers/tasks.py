"""Background task functions for the arq worker.

Phase 2 executes the full supervisor workflow: ``run_workflow`` is enqueued
by the API; on failure arq retries the job (``max_tries``) and every attempt
after the first resumes the LangGraph run from its Postgres checkpoint with a
``None`` input. A killed worker's in-flight job is re-delivered on restart,
which is what makes resumability real: the checkpoint survives the process,
the lock TTL bounds takeover time, and a workflow parked on a human approval
stays parked until the approvals API enqueues ``resume_workflow``.
"""

import asyncio
import logging
import sys
from typing import Any
from uuid import UUID

from arq import Retry

# Windows: psycopg's async pool (LangGraph checkpointer) cannot run on the
# default ProactorEventLoop; use the selector loop so the worker can connect
# to Postgres. Linux/Docker uses the selector loop by default and is unaffected.
if sys.platform == "win32":  # pragma: no cover
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from sqlalchemy import text

from app.agents.project_manager.schemas import PlannedTask, TaskPlan
from app.agents.research_analyst.schemas import (
    Analysis,
    Finding,
    ResearchPlan,
    ResearchReport,
    Understanding,
)
from app.agents.shared.tool_registry import close_tool_registry, init_tool_registry
from app.core.logging import log_extra, setup_logging
from app.db.session import get_session_factory, init_engine
from app.integrations import checkpoint as checkpoint_mod
from app.integrations.redis import close_redis, init_redis
from app.services.workflow_runner import WorkflowNotFoundError, WorkflowRunner

logger = logging.getLogger(__name__)

# Pydantic state types the checkpoint serializer may reconstruct when a
# resumed run reads back its own state (docs/DATA_MODEL.md: thread = workflow).
ORCHESTRATOR_STATE_TYPES: tuple[type, ...] = (
    TaskPlan,
    PlannedTask,
    Understanding,
    ResearchPlan,
    Finding,
    Analysis,
    ResearchReport,
)

# Keep in sync with WorkerSettings.max_tries: the runner only marks a workflow
# failed on the last retry, so earlier attempts can resume from checkpoints.
MAX_JOB_TRIES = 3


async def ping(ctx: dict[str, Any]) -> str:
    """Trivial round-trip: proves the queue loop works end to end."""
    return "pong"


async def check_database(ctx: dict[str, Any]) -> bool:
    """Worker-side DB reachability probe (used by ops and tests)."""
    async with get_session_factory()() as session:
        result = await session.execute(text("SELECT 1"))
        return bool(result.scalar_one())


async def run_workflow(ctx: dict[str, Any], workflow_id: str) -> str:
    """Execute (or resume) one workflow: plan → approve → execute → finish.
    First run claims the row; later attempts continue from the last checkpoint."""
    return await _execute(ctx, workflow_id)


async def resume_workflow(ctx: dict[str, Any], workflow_id: str) -> str:
    """Resume a workflow that died mid-run (manual re-enqueue or recovery)."""
    return await _execute(ctx, workflow_id)


async def _execute(ctx: dict[str, Any], workflow_id: str) -> str:
    try:
        await WorkflowRunner(UUID(workflow_id)).run(final_attempt=_is_final_attempt(ctx))
        return "completed"
    except WorkflowNotFoundError:
        logger.warning("job for missing workflow", extra=log_extra(workflow_id=workflow_id))
        return "not_found"
    except Exception as exc:
        job_try = int(ctx.get("job_try", 1))
        if job_try < MAX_JOB_TRIES and not _is_permanent_failure(exc):
            delay = min(2**job_try, 30)
            logger.warning(
                "workflow job failed; scheduling bounded retry",
                extra=log_extra(
                    workflow_id=workflow_id,
                    job_try=job_try,
                    max_tries=MAX_JOB_TRIES,
                    retry_after_seconds=delay,
                    error_type=type(exc).__name__,
                ),
            )
            raise Retry(defer=delay) from exc
        raise


def _is_final_attempt(ctx: dict[str, Any]) -> bool:
    return int(ctx.get("job_try", 1)) >= MAX_JOB_TRIES


def _is_permanent_failure(exc: Exception) -> bool:
    """Avoid repeating calls for configuration, auth, and invalid model errors."""
    from app.agents.shared.errors import AgentConfigurationError
    from app.integrations.llm_gateway import (
        LLMAuthError,
        LLMBadRequestError,
        LLMConfigurationError,
        LLMModelUnavailableError,
        LLMResponseError,
    )

    return isinstance(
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


async def startup(ctx: dict[str, Any]) -> None:
    setup_logging()
    init_engine()
    init_redis()
    await checkpoint_mod.init_checkpointer(
        serde=checkpoint_mod.build_serde(ORCHESTRATOR_STATE_TYPES)
    )
    # Tools are optional: a server that cannot start must not stop the worker.
    # The registry still enforces the allowlist, and agents report missing
    # tools honestly instead of assuming they ran.
    try:
        await init_tool_registry()
    except Exception as exc:  # noqa: BLE001  # see above
        logger.warning(
            "tool registry unavailable",
            extra=log_extra(error_type=type(exc).__name__, error=str(exc)),
            exc_info=True,
        )
    logger.info("worker started", extra=log_extra(worker_id=ctx.get("worker_id", "unknown")))


async def shutdown(ctx: dict[str, Any]) -> None:
    await close_tool_registry()
    await checkpoint_mod.close_checkpointer()
    await close_redis()
    logger.info("worker stopped")
