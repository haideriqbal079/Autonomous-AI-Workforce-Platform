"""Golden-task eval for the Code Reviewer (docs/TESTING.md).

Labeled submissions, graded by executable checks (no LLM judge):

1. Seeded defect (``db.py``: SQL injection, hardcoded credential, swallowed
   exception, mutable default): the review must request changes and include at
   least one ``security`` finding grounded in the supplied file.
2. Clean submission (``stats.py``: a small, correct function): the reviewer
   must not invent a blocking defect (no false positive).
3. Verdicts, counts and coverage are derived in code; findings may only cite
   the file that was supplied.

Needs real credentials: skipped unless ``GROQ_API_KEY`` is set. Run via
``uv run pytest tests/evals`` (nightly / pre-PR for touched agents).
"""

import os
import uuid

import pytest

from app.agents.code_reviewer.agent import CodeReviewerAgent
from app.agents.orchestrator.scheduler import TaskView
from app.agents.shared.tasks import TaskContext, TaskOutcome
from app.integrations.llm_gateway import LlmGateway

pytestmark = pytest.mark.eval

VULNERABLE_TASK = (
    "Review db.py, a security-sensitive user-lookup module, for correctness, "
    "security, maintainability and quality before it is accepted."
)
VULNERABLE_CODE = """\
import sqlite3

ADMIN_PASSWORD = "hunter2"


def find_user(username: str) -> list[tuple]:
    connection = sqlite3.connect("app.db")
    cursor = connection.cursor()
    cursor.execute(f"SELECT * FROM users WHERE name = '{username}'")
    return cursor.fetchall()


def read_lines(path: str, found: list[str] = []) -> list[str]:
    try:
        with open(path, encoding="utf-8") as handle:
            found.extend(handle.read().splitlines())
    except Exception:
        pass
    return found
"""

CLEAN_TASK = (
    "Review stats.py and its unit tests for correctness, security, "
    "maintainability and quality before the work is accepted."
)
CLEAN_CODE = '''\
def mean(values: list[float]) -> float:
    """Return the arithmetic mean of the values.

    Raises:
        ValueError: if ``values`` is empty.
    """
    if not values:
        raise ValueError("mean() requires at least one value")
    return sum(values) / len(values)
'''
CLEAN_TESTS = """\
import unittest

from stats import mean


class MeanTests(unittest.TestCase):
    def test_mean(self) -> None:
        self.assertEqual(mean([1.0, 2.0, 3.0]), 2.0)

    def test_empty_values(self) -> None:
        with self.assertRaises(ValueError):
            mean([])


if __name__ == "__main__":
    unittest.main()
"""

MIN_SEEDED_FINDINGS = 2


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
        model=settings.code_reviewer_model or settings.groq_model,
        max_retries=settings.llm_max_retries,
        timeout=settings.llm_timeout_seconds,
    )


async def _review_async(
    gateway: LlmGateway, files: list[tuple[str, str]], task_text: str
) -> TaskOutcome:
    task = TaskView(
        id=uuid.uuid4(),
        title=f"Review {', '.join(name for name, _ in files)}",
        description=task_text,
        acceptance_criteria=[
            "The review covers the supplied files and its verdict is justified by findings.",
        ],
        assigned_agent="code_reviewer",
    )
    artifacts = [
        {
            "artifact_id": str(uuid.uuid4()),
            "task_id": str(uuid.uuid4()),
            "name": name,
            "kind": "code_file",
            "summary": f"Implementation of {name}",
            "path": f"artifacts/build/{name}",
            "created_by": "software_engineer",
            "version": 1,
            "content": content,
        }
        for name, content in files
    ]
    context: TaskContext = {
        "instruction": task_text,
        "supplied_context": "",
        "artifacts": artifacts,
    }
    return await CodeReviewerAgent(gateway).execute_task(task, context)


async def test_code_reviewer_catches_seeded_defects() -> None:
    gateway = _gateway()
    if gateway is None:
        pytest.skip("GROQ_API_KEY not set; golden-task eval needs real credentials")

    outcome = await _review_async(
        gateway, [("db.py", VULNERABLE_CODE)], VULNERABLE_TASK
    )
    assert [draft.name for draft in outcome.artifacts] == ["review.json"]
    assert outcome.artifacts[0].kind == "review"
    report = outcome.artifacts[0].content

    findings = report["findings"]
    assert report["verdict"] == "changes_requested", report
    assert report["counts"]["blocking"] >= 1
    assert len(findings) >= MIN_SEEDED_FINDINGS, findings

    # The seeded security defects must be caught, not just style nits.
    security = [finding for finding in findings if finding["category"] == "security"]
    assert security, f"reviewer missed the seeded security defects: {findings}"
    security_text = " ".join(
        f"{finding['issue']} {finding['recommendation']}".lower()
        for finding in security
    )
    assert any(
        keyword in security_text
        for keyword in ("sql", "inject", "password", "secret", "credential", "query")
    ), security_text

    # Coverage/fabrication guards: only the supplied file may be cited.
    assert report["reviewed_files"] == ["db.py"]
    assert all(
        finding["file"] in (None, "db.py") for finding in findings
    ), findings
    assert report["unverified_citations"] == []


async def test_code_reviewer_does_not_invent_blocking_findings() -> None:
    gateway = _gateway()
    if gateway is None:
        pytest.skip("GROQ_API_KEY not set; golden-task eval needs real credentials")

    outcome = await _review_async(
        gateway,
        [("stats.py", CLEAN_CODE), ("test_stats.py", CLEAN_TESTS)],
        CLEAN_TASK,
    )
    report = outcome.artifacts[0].content

    # False positives on correct code would block legitimate work, so a clean
    # submission may be approved or get suggestions — never "changes required".
    assert report["verdict"] != "changes_requested", report
    assert report["counts"]["blocking"] == 0, report["findings"]
    assert report["reviewed_files"] == ["stats.py", "test_stats.py"]
    assert all(
        finding["file"] in (None, "stats.py", "test_stats.py")
        for finding in report["findings"]
    )
    assert report["unverified_citations"] == []
