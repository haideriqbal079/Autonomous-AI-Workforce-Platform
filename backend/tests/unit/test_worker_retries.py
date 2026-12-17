from uuid import uuid4

import pytest
from arq import Retry

from app.agents.shared.errors import AgentConfigurationError
from app.integrations.llm_gateway import LLMConnectionError
from app.services.workflow_runner import WorkflowNotFoundError
from app.workers import tasks


class RunnerStub:
    error: Exception | None = None
    final_attempts: list[bool] = []

    def __init__(self, _workflow_id) -> None:
        pass

    async def run(self, *, final_attempt: bool) -> None:
        type(self).final_attempts.append(final_attempt)
        if type(self).error is not None:
            raise type(self).error


@pytest.fixture(autouse=True)
def reset_runner_stub() -> None:
    RunnerStub.error = None
    RunnerStub.final_attempts = []


async def test_transient_llm_failure_uses_arq_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    RunnerStub.error = LLMConnectionError("provider unreachable")
    monkeypatch.setattr(tasks, "WorkflowRunner", RunnerStub)

    with pytest.raises(Retry) as exc_info:
        await tasks._execute({"job_try": 1}, str(uuid4()))

    assert exc_info.value.defer_score == 2_000
    assert RunnerStub.final_attempts == [False]


async def test_permanent_agent_configuration_failure_is_not_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    RunnerStub.error = AgentConfigurationError("agents unavailable")
    monkeypatch.setattr(tasks, "WorkflowRunner", RunnerStub)

    with pytest.raises(AgentConfigurationError):
        await tasks._execute({"job_try": 1}, str(uuid4()))

    assert RunnerStub.final_attempts == [False]


async def test_final_transient_failure_propagates_for_terminal_persistence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    RunnerStub.error = LLMConnectionError("provider unreachable")
    monkeypatch.setattr(tasks, "WorkflowRunner", RunnerStub)

    with pytest.raises(LLMConnectionError):
        await tasks._execute({"job_try": tasks.MAX_JOB_TRIES}, str(uuid4()))

    assert RunnerStub.final_attempts == [True]


async def test_missing_workflow_does_not_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    RunnerStub.error = WorkflowNotFoundError("missing")
    monkeypatch.setattr(tasks, "WorkflowRunner", RunnerStub)

    result = await tasks._execute({"job_try": 1}, str(uuid4()))

    assert result == "not_found"
