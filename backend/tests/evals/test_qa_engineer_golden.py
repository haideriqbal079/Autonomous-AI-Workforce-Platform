"""Golden-task eval for the QA Engineer (docs/TESTING.md).

Seeded-bug submissions, graded by executable checks (no LLM judge):

1. **Known defect must be found**: the injected bug makes a submitted unit test
   fail, so the QA verdict must be ``failed`` with a real non-zero exit code —
   even though the Software Engineer's report claims a successful run.
2. **Clean submission must not be failed**: correct code with passing tests
   must not produce a false ``failed`` verdict, and the work must actually have
   been executed in the sandbox.
3. The report's evidence is what ran (argvs, exit codes), the SE claims stay
   labelled as claims, and the implementation round judged is recorded.

Needs real credentials and Docker: skipped unless ``GROQ_API_KEY`` is set and
the daemon is reachable. Run via ``uv run pytest tests/evals`` (nightly /
pre-PR for touched agents).
"""

import os
import uuid

import pytest

from app.agents.orchestrator.scheduler import TaskView
from app.agents.qa_engineer.agent import QaEngineerAgent
from app.agents.shared.tasks import TaskContext, TaskOutcome
from app.integrations.llm_gateway import LlmGateway
from app.integrations.sandbox import SandboxClient

pytestmark = pytest.mark.eval

INSTRUCTION = (
    "Verify calculator.py against its acceptance criteria. Run the submitted "
    "unit tests in test_calculator.py inside the sandbox; do not modify the "
    "code."
)
CRITERIA = ["The submitted unit tests all pass when run in the sandbox."]

CORRECT_CALCULATOR = """\
def add(a: int, b: int) -> int:
    \"\"\"Return the sum of two integers.\"\"\"
    return a + b
"""
BUGGY_CALCULATOR = """\
def add(a: int, b: int) -> int:
    \"\"\"Return the sum of two integers.\"\"\"
    return a - b
"""
TEST_FILE = """\
import unittest

from calculator import add


class CalculatorTests(unittest.TestCase):
    def test_add_positive(self) -> None:
        self.assertEqual(add(2, 3), 5)

    def test_add_negative(self) -> None:
        self.assertEqual(add(-1, 1), 0)


if __name__ == "__main__":
    unittest.main()
"""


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
        model=settings.qa_engineer_model or settings.groq_model,
        max_retries=settings.llm_max_retries,
        timeout=settings.llm_timeout_seconds,
    )


def _code_artifact(task_id: str, name: str, content: str) -> dict:
    return {
        "artifact_id": str(uuid.uuid4()),
        "task_id": task_id,
        "name": name,
        "kind": "code_file",
        "summary": f"Implementation file {name}",
        "path": f"artifacts/build/{name}",
        "created_by": "software_engineer",
        "version": 1,
        "content": content,
    }


def _claimed_success(task_id: str) -> dict:
    """The Software Engineer's report claims the tests passed (a claim)."""
    return {
        "artifact_id": str(uuid.uuid4()),
        "task_id": task_id,
        "name": "report.json",
        "kind": "report",
        "summary": "Engineer reports a successful sandbox run",
        "path": "artifacts/build/report.json",
        "created_by": "software_engineer",
        "version": 1,
        "content": {
            "title": "Calculator",
            "execution": {
                "command": ["python", "-m", "unittest", "test_calculator"],
                "exit_code": 0,
                "timed_out": False,
                "stdout": "OK",
                "stderr": "",
                "duration_ms": 10,
            },
        },
    }


async def _verify(
    gateway: LlmGateway, calculator_source: str
) -> tuple[TaskOutcome, str]:
    task = TaskView(
        id=uuid.uuid4(),
        title="Verify the calculator implementation",
        description=INSTRUCTION,
        acceptance_criteria=list(CRITERIA),
        assigned_agent="qa_engineer",
    )
    implementation_id = str(uuid.uuid4())
    context: TaskContext = {
        "instruction": INSTRUCTION,
        "supplied_context": "",
        "artifacts": [
            _code_artifact(implementation_id, "calculator.py", calculator_source),
            _code_artifact(implementation_id, "test_calculator.py", TEST_FILE),
            _claimed_success(implementation_id),
        ],
    }
    sandbox = SandboxClient()
    try:
        outcome = await QaEngineerAgent(gateway, sandbox=sandbox).execute_task(
            task, context
        )
    finally:
        sandbox.close()
    return outcome, implementation_id


async def test_qa_engineer_finds_the_seeded_bug(docker_available: bool) -> None:
    gateway = _gateway()
    if gateway is None:
        pytest.skip("GROQ_API_KEY not set; golden-task eval needs real credentials")
    if not docker_available:
        pytest.skip("Docker not available; the sandboxed eval needs it")

    outcome, implementation_id = await _verify(gateway, BUGGY_CALCULATOR)
    assert [draft.name for draft in outcome.artifacts] == ["qa_report.json"]
    assert outcome.artifacts[0].kind == "qa_report"
    report = outcome.artifacts[0].content

    # The defect is found by actually running the tests: failed is decisive.
    assert report["verdict"] == "failed", report
    assert report["commands_executed"] >= 1, report
    assert report["tests_failed"] >= 1, report
    assert any(command["exit_code"] not in (0, None) for command in report["commands"])
    assert report["infrastructure_errors"] == []

    # The engineer's "everything passed" claim is retained as a claim only.
    claimed = report["claimed_evidence"]
    assert claimed, "the engineer's self-reported run should be recorded as a claim"
    assert claimed[0]["claimed_execution"]["exit_code"] == 0

    # The judged implementation round is derived from the supplied artifacts.
    assert report["implementation_rounds"] == [
        {"task_id": implementation_id, "attempt": 1}
    ]


async def test_qa_engineer_does_not_fail_clean_work(docker_available: bool) -> None:
    gateway = _gateway()
    if gateway is None:
        pytest.skip("GROQ_API_KEY not set; golden-task eval needs real credentials")
    if not docker_available:
        pytest.skip("Docker not available; the sandboxed eval needs it")

    outcome, implementation_id = await _verify(gateway, CORRECT_CALCULATOR)
    report = outcome.artifacts[0].content

    # No false failure: the tests it actually ran all pass.
    assert report["verdict"] != "failed", report
    assert report["commands_executed"] >= 1, report
    assert report["tests_failed"] == 0, report
    assert report["infrastructure_errors"] == []
    assert all(
        command["exit_code"] == 0 for command in report["commands"]
    ), report["commands"]
    assert report["implementation_rounds"] == [
        {"task_id": implementation_id, "attempt": 1}
    ]
