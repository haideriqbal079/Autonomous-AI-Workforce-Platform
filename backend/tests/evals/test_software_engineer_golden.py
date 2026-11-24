"""Golden-task eval for the Software Engineer (docs/TESTING.md).

One fixed build task, graded by executable checks (no LLM judge):

1. The agent produces at least one ``code_file`` plus the ``report.json``.
2. The generated entrypoint runs in the **real** Docker sandbox and exits 0.
3. Its captured stdout contains the required answer (55), i.e. the code the
   model wrote actually solves the task.
4. The report's execution evidence matches that real result (exit code,
   stdout, command) — it cannot claim a run that did not happen.

Needs real credentials and Docker: skipped unless ``GROQ_API_KEY`` is set and
the daemon is reachable. Run via ``uv run pytest tests/evals`` (nightly /
pre-PR for touched agents).
"""

import os
import uuid

import pytest

from app.agents.orchestrator.scheduler import TaskView
from app.agents.shared.tasks import TaskContext
from app.agents.software_engineer.agent import SoftwareEngineerAgent
from app.agents.software_engineer.graph import SANDBOX_NOTE
from app.integrations.llm_gateway import LlmGateway
from app.integrations.sandbox import SandboxClient

pytestmark = pytest.mark.eval

TASK = (
    "Write a self-contained Python program that computes and prints the sum of "
    "the integers from 1 through 10. It must print exactly one line containing "
    "only the resulting number, read no input, and use no network access."
)
CRITERIA = [
    "The submission contains a runnable Python entrypoint.",
    "Running the entrypoint exits 0 and prints 55.",
]
EXPECTED_OUTPUT = "55"


def _gateway() -> LlmGateway | None:
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return None
    from app.core.config import get_settings

    settings = get_settings()
    return LlmGateway(
        provider=settings.llm_provider,
        api_key=api_key,
        base_url=settings.groq_base_url,
        model=settings.software_engineer_model or settings.groq_model,
        max_retries=settings.llm_max_retries,
        timeout=settings.llm_timeout_seconds,
    )


async def test_software_engineer_golden_task(docker_available: bool) -> None:
    gateway = _gateway()
    if gateway is None:
        pytest.skip("GROQ_API_KEY not set; golden-task eval needs real credentials")
    if not docker_available:
        pytest.skip("Docker not available; the sandboxed eval needs it")

    task = TaskView(
        id=uuid.uuid4(),
        title="Sum the integers from 1 to 10",
        description=TASK,
        acceptance_criteria=list(CRITERIA),
        assigned_agent="software_engineer",
    )
    sandbox = SandboxClient()
    try:
        outcome = await SoftwareEngineerAgent(gateway, sandbox=sandbox).execute_task(
            task, TaskContext(instruction=TASK, supplied_context="")
        )
    finally:
        sandbox.close()

    code_files = [draft for draft in outcome.artifacts if draft.kind == "code_file"]
    reports = [draft for draft in outcome.artifacts if draft.name == "report.json"]
    assert code_files, "agent produced no code files"
    assert len(reports) == 1, f"expected one report.json, got {len(reports)}"
    report = reports[0].content

    # 1. The entrypoint is one of the generated files, and every file has body.
    entrypoint = report["entrypoint"]
    assert entrypoint in {draft.name for draft in code_files}
    assert all(str(draft.content).strip() for draft in code_files)

    # 2-3. The generated program really ran in the sandbox and solved the task.
    execution = report["execution"]
    assert execution["command"] == ["python", entrypoint]
    assert execution["timed_out"] is False, execution
    assert execution["exit_code"] == 0, execution
    assert EXPECTED_OUTPUT in execution["stdout"], execution

    # 4. The evidence is the captured result, and the sandbox limitation is
    #    stated rather than hidden.
    assert SANDBOX_NOTE in report["limitations"]
    assert outcome.summary.strip()
