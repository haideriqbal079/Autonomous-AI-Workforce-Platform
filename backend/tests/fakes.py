"""Test doubles shared across unit and integration tests."""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from app.agents.orchestrator.gates import GateSnapshot, GateVerdict
from app.agents.orchestrator.scheduler import TaskView, can_retry
from app.agents.project_manager.schemas import TaskPlan
from app.agents.shared.tasks import bounded_artifact_content
from app.core.config import get_settings
from app.integrations.llm_gateway import LLMResponse
from app.integrations.sandbox import SandboxResult, SandboxSpec


def research_responses() -> dict[str, dict[str, Any]]:
    """Schema-valid canned output per research node (dispatched via the
    prompts' ``Node: <name>`` marker)."""
    return {
        "understand": {
            "restated_goal": "Assess the pilot.",
            "scope": "Scope in and out.",
            "key_questions": ["What did the pilot show?"],
            "assumptions": ["Pilot data is representative."],
            "supplied_inputs": ["user-brief", "metrics-export"],
        },
        "plan": {
            "strategy": "Analyze supplied evidence.",
            "steps": [
                {
                    "title": "Review brief",
                    "purpose": "Ground claims",
                    "method": "supplied_context_analysis",
                }
            ],
            "planned_queries": ["What does the brief claim?"],
            "tool_support": "none_available",
        },
        "analyze": {
            "findings": [
                {
                    "claim": "The pilot hit its adoption target.",
                    "basis": "supplied_context",
                    "source_ref": "user-brief",
                    "confidence": "high",
                },
                {
                    "claim": "Costs likely decline at scale.",
                    "basis": "model_analysis",
                    "source_ref": None,
                    "confidence": "medium",
                },
            ],
            "gaps": ["No external benchmarks available."],
            "limitations": ["No external verification possible."],
        },
        "synthesize": {
            "synthesis": "Evidence supports the adoption claim; cost claims are weaker.",
            "gaps": ["External benchmarks missing."],
            "limitations": ["No external verification possible."],
        },
        "report": {
            "title": "Pilot assessment",
            "summary": "The pilot met adoption targets; cost conclusions are tentative.",
            "methodology_notes": "Supplied-context analysis with model reasoning; no tools.",
            "limitations": ["No external verification possible."],
            # Sabotage attempt: the model must NOT control the source list.
            "sources": ["https://fabricated.example.com"],
        },
    }


class FakeResearchGateway:
    """Records per-node calls and returns canned schema-valid JSON.

    ``fail_after`` simulates a worker crash: after N successful calls, the
    next call raises — used to prove checkpoint resume (nodes already done
    are not re-executed).
    """

    provider = "fake"
    default_model = "fake-model"

    def __init__(
        self,
        payload: dict[str, dict[str, Any]] | None = None,
        *,
        fail_after: int | None = None,
    ) -> None:
        self._payload = payload if payload is not None else research_responses()
        self._fail_after = fail_after
        self.calls: list[str] = []
        self.max_tokens: dict[str, int] = {}
        self.prompts: list[str] = []

    async def complete(
        self,
        messages: Any,
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        user = messages[-1]["content"]
        node = user.rsplit("Node: ", 1)[1].strip()
        if self._fail_after is not None and len(self.calls) >= self._fail_after:
            raise RuntimeError(f"simulated crash at node {node}")
        self.calls.append(node)
        self.prompts.append(user)
        self.max_tokens[node] = max_tokens or 0
        return LLMResponse(
            content=json.dumps(self._payload[node]), model=model or self.default_model
        )


class FakeCodeGateway:
    """Records per-node calls and returns canned schema-valid JSON for the
    Software Engineer graph (``Node: plan/code/report`` markers)."""

    provider = "fake"
    default_model = "fake-code-model"

    def __init__(self, payload: dict[str, dict[str, Any]] | None = None) -> None:
        self._payload = payload if payload is not None else software_responses()
        self.calls: list[str] = []

    async def complete(
        self,
        messages: Any,
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        user = messages[-1]["content"]
        node = user.rsplit("Node: ", 1)[1].strip()
        self.calls.append(node)
        return LLMResponse(
            content=json.dumps(self._payload[node]), model=model or self.default_model
        )


class FakeReviewerGateway(FakeCodeGateway):
    """Same per-node dispatch as ``FakeCodeGateway`` (``Node: analyze/report``),
    named for the Code Reviewer so tests say what they mean.

    ``prompts`` keeps the user message of every call so tests can assert what
    the reviewer was actually shown."""

    default_model = "fake-review-model"

    def __init__(self, payload: dict[str, dict[str, Any]] | None = None) -> None:
        super().__init__(payload if payload is not None else review_responses())
        self.prompts: list[str] = []

    async def complete(
        self,
        messages: Any,
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        self.prompts.append(messages[-1]["content"])
        return await super().complete(
            messages,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            json_mode=json_mode,
        )


class FakeQaGateway(FakeCodeGateway):
    """Same per-node dispatch as ``FakeCodeGateway`` (``Node: plan/report``),
    named for the QA Engineer. ``prompts`` keeps every user message so tests can
    assert what QA was shown (untrusted-data framing, unverified claims)."""

    default_model = "fake-qa-model"

    def __init__(self, payload: dict[str, dict[str, Any]] | None = None) -> None:
        super().__init__(payload if payload is not None else qa_responses())
        self.prompts: list[str] = []

    async def complete(
        self,
        messages: Any,
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        self.prompts.append(messages[-1]["content"])
        return await super().complete(
            messages,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            json_mode=json_mode,
        )


class FakeLlmCallSink:
    """In-memory ``LlmCallSink``: collects records without a database."""

    def __init__(self) -> None:
        self.records: list[Any] = []

    async def record(self, record: Any) -> None:
        self.records.append(record)


class RotatingGateway(FakeCodeGateway):
    """Per-pass canned payloads for gate/revision tests.

    ``passes`` is a list of ``{node: payload}`` maps: the first graph pass uses
    ``passes[0]``, the next one ``passes[1]``, and the last entry repeats. A pass
    starts when the graph's entry node is called (``plan`` for the Software
    Engineer/QA, ``analyze`` for the reviewer), which models round 1 vs. round 2
    of the same agent across a revision.
    """

    def __init__(
        self,
        passes: list[dict[str, dict[str, Any]]],
        *,
        entry_node: str,
        default_model: str = "fake-rotating-model",
    ) -> None:
        super().__init__(passes[0])
        self._passes = passes
        self._entry_node = entry_node
        self._index = 0
        self._started = False
        self.default_model = default_model
        self.prompts: list[str] = []

    async def complete(
        self,
        messages: Any,
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        user = messages[-1]["content"]
        node = user.rsplit("Node: ", 1)[1].strip()
        if node == self._entry_node:
            if self._started:
                self._index = min(self._index + 1, len(self._passes) - 1)
            self._started = True
        self.prompts.append(user)
        self.calls.append(node)
        return LLMResponse(
            content=json.dumps(self._passes[self._index][node]),
            model=model or self.default_model,
        )


def fake_sink() -> FakeLlmCallSink:
    return FakeLlmCallSink()


def valid_plan_payload(strategy: str = "Two independent scans then synthesis.") -> dict[str, Any]:
    """Schema- and semantically-valid PM plan (two independent research tasks)."""
    return {
        "strategy": strategy,
        "tasks": [
            {
                "key": "scan-a",
                "title": "Scan A",
                "description": "Analyze supplied context for dimension A.",
                "acceptance_criteria": ["Dimension A covered"],
                "assigned_agent": "research_analyst",
                "depends_on": [],
            },
            {
                "key": "scan-b",
                "title": "Scan B",
                "description": "Analyze supplied context for dimension B.",
                "acceptance_criteria": ["Dimension B covered"],
                "assigned_agent": "research_analyst",
                "depends_on": [],
            },
        ],
    }


def dependent_plan_payload() -> dict[str, Any]:
    """A valid plan where scan-b depends on scan-a's output."""
    payload = valid_plan_payload("Sequential dependency.")
    payload["tasks"][1]["depends_on"] = ["scan-a"]
    return payload


def mixed_plan_payload(strategy: str = "Research in parallel with a build.") -> dict[str, Any]:
    """A valid plan assigning BOTH available specialists (independent tasks):
    one research_analyst task and one software_engineer task with its mandatory
    review + QA gate chain."""
    payload = valid_plan_payload(strategy)
    payload["tasks"].extend(
        [
            {
                "key": "build-greeter",
                "title": "Build greeter script",
                "description": "Write and run a Python script that prints a greeting.",
                "acceptance_criteria": ["Script exits 0", "Prints the greeting"],
                "assigned_agent": "software_engineer",
                "depends_on": [],
            },
            {
                "key": "review-greeter",
                "title": "Review greeter script",
                "description": "Review the generated greeter script for defects.",
                "acceptance_criteria": ["Every file is reviewed", "Findings are actionable"],
                "assigned_agent": "code_reviewer",
                "depends_on": ["build-greeter"],
            },
            {
                "key": "verify-greeter",
                "title": "Verify greeter script",
                "description": "Run the implementation in the sandbox and report evidence.",
                "acceptance_criteria": ["Script exits 0", "Prints the greeting"],
                "assigned_agent": "qa_engineer",
                "depends_on": ["build-greeter"],
            },
        ]
    )
    return payload


def data_analyst_responses() -> dict[str, dict[str, Any]]:
    """Schema-valid canned output per Data Analyst node (``plan/code/report``)."""
    return {
        "plan": {
            "approach": (
                "Read sales.csv with pandas, sum revenue by region, write the "
                "numbers to result.json and a bar chart."
            ),
            "language": "python",
            "files": [{"path": "analysis.py", "purpose": "Computes revenue by region"}],
            "entrypoint": "analysis.py",
            "charts": [{"filename": "chart.png", "title": "Revenue by region", "kind": "bar"}],
        },
        "code": {
            "files": [
                {
                    "path": "analysis.py",
                    "content": (
                        "import json\n"
                        "import pandas as pd\n"
                        "frame = pd.read_csv('sales.csv')\n"
                        "by_region = frame.groupby('region')['revenue'].sum()\n"
                        "json.dump({'headline': 'North leads', "
                        "'metrics': {'north': float(by_region['north'])}}, "
                        "open('result.json', 'w'))\n"
                        "print(by_region)\n"
                    ),
                }
            ],
            "entrypoint": "analysis.py",
        },
        "report": {
            "title": "Revenue by region",
            "summary": "North leads revenue in the uploaded sales dataset.",
            "methodology_notes": "pandas aggregation executed in the data sandbox.",
            "limitations": ["Only the uploaded sample was analysed."],
        },
    }


def software_responses() -> dict[str, dict[str, Any]]:
    """Schema-valid canned output per Software Engineer node (dispatched via
    the prompts' ``Node: <name>`` marker)."""
    return {
        "plan": {
            "approach": "Single stdlib-only script that prints the greeting.",
            "language": "python",
            "files": [{"path": "hello.py", "purpose": "Prints the greeting"}],
            "entrypoint": "hello.py",
        },
        "code": {
            "files": [
                {
                    "path": "hello.py",
                    "content": "print('hello from the sandbox')\n",
                }
            ],
            "entrypoint": "hello.py",
        },
        "report": {
            "title": "Greeter script",
            "summary": "Greeting script created and executed in the sandbox.",
            "methodology_notes": (
                "One stdlib-only Python file executed as `python hello.py` "
                "inside the Docker sandbox."
            ),
            "limitations": ["Output verified only via captured stdout."],
        },
    }


QA_CRITERIA: tuple[str, ...] = (
    "Script exits 0 and prints the greeting",
    "Submitted tests pass",
)


def qa_responses() -> dict[str, dict[str, Any]]:
    """Schema-valid canned QA Engineer output per node (plan/report markers).

    The coverage entries mirror ``QA_CRITERIA`` so a task using those criteria
    can reach ``passed``; tests override the payload for other cases."""
    return {
        "plan": {
            "approach": "Run the submission's own unittest module in the sandbox.",
            "test_files": ["test_greeter.py"],
            "commands": [
                {
                    "argv": ["python", "-m", "unittest", "test_greeter"],
                    "purpose": "Run the submitted unittest suite.",
                }
            ],
        },
        "report": {
            "title": "QA verification of the greeter script",
            "summary": (
                "The submitted unittest suite ran in the sandbox and passed; both "
                "acceptance criteria are demonstrated by that run."
            ),
            "criteria_coverage": [
                {
                    "criterion": QA_CRITERIA[0],
                    "status": "covered",
                    "evidence": "`python -m unittest test_greeter` exited 0.",
                },
                {
                    "criterion": QA_CRITERIA[1],
                    "status": "covered",
                    "evidence": "`Ran 2 tests ... OK` on the captured stderr.",
                },
            ],
            "recommendations": [],
            "residual_risks": ["Behaviour was verified only for the tested input."],
        },
    }


def software_responses_with_tests() -> dict[str, dict[str, Any]]:
    """Software Engineer output that includes its own stdlib unittest suite."""
    payload = software_responses()
    payload["plan"]["files"] = [
        {"path": "hello.py", "purpose": "Prints the greeting"},
        {"path": "test_greeter.py", "purpose": "Asserts the greeting output"},
    ]
    payload["code"]["files"] = [
        {"path": "hello.py", "content": "print('hello from the sandbox')\n"},
        {
            "path": "test_greeter.py",
            "content": (
                "import unittest\n"
                "from contextlib import redirect_stdout\n"
                "from io import StringIO\n"
                "import hello\n\n\n"
                "class GreeterTest(unittest.TestCase):\n"
                "    def test_prints_greeting(self):\n"
                "        buffer = StringIO()\n"
                "        with redirect_stdout(buffer):\n"
                "            exec(open(hello.__file__).read(), {})\n"
                "        self.assertIn('hello', buffer.getvalue())\n\n\n"
                "if __name__ == '__main__':\n"
                "    unittest.main()\n"
            ),
        },
    ]
    return payload


def qa_plan_payload() -> dict[str, Any]:
    """Plan where a code task is followed by the mandatory review and an
    independent QA verification (full gate chain)."""
    return {
        "strategy": "Build the script with tests, then review and verify it.",
        "tasks": [
            {
                "key": "build-greeter",
                "title": "Build greeter script",
                "description": (
                    "Write a Python script that prints a greeting and include its "
                    "own stdlib unittest tests."
                ),
                "acceptance_criteria": list(QA_CRITERIA),
                "assigned_agent": "software_engineer",
                "depends_on": [],
            },
            {
                "key": "review-greeter",
                "title": "Review greeter script",
                "description": "Review the generated greeter script for defects.",
                "acceptance_criteria": ["Every file is reviewed", "Findings are actionable"],
                "assigned_agent": "code_reviewer",
                "depends_on": ["build-greeter"],
            },
            {
                "key": "verify-greeter",
                "title": "Verify greeter script",
                "description": "Run the submitted tests in the sandbox and report evidence.",
                "acceptance_criteria": list(QA_CRITERIA),
                "assigned_agent": "qa_engineer",
                "depends_on": ["build-greeter"],
            },
        ],
    }


def review_responses() -> dict[str, dict[str, Any]]:
    """Schema-valid canned Code Reviewer output per node.

    Default is one non-blocking quality finding (verdict
    ``approved_with_suggestions``); tests override the payload for blocking or
    clean-review cases."""
    return {
        "analyze": {
            "findings": [
                {
                    "category": "quality",
                    "severity": "non_blocking",
                    "file": "hello.py",
                    "line": 1,
                    "issue": "No test asserts the printed greeting.",
                    "recommendation": (
                        "Add a test that captures stdout and asserts the greeting."
                    ),
                }
            ],
            "notes": ["Inspected the single submitted file plus sandbox evidence."],
        },
        "report": {
            "title": "Review of the greeter script",
            "summary": (
                "The script is small and readable and ran cleanly in the sandbox; "
                "one non-blocking quality suggestion remains."
            ),
            "residual_risks": ["Behaviour was verified only via captured stdout."],
        },
    }


def reviewed_build_plan_payload() -> dict[str, Any]:
    """Plan where a code task is followed by a review of it and its QA gate."""
    return {
        "strategy": "Build the script, then have a separate agent review it and QA verify it.",
        "tasks": [
            {
                "key": "build-greeter",
                "title": "Build greeter script",
                "description": "Write and run a Python script that prints a greeting.",
                "acceptance_criteria": ["Script exits 0", "Prints the greeting"],
                "assigned_agent": "software_engineer",
                "depends_on": [],
            },
            {
                "key": "review-greeter",
                "title": "Review greeter script",
                "description": "Review the generated greeter script for defects.",
                "acceptance_criteria": ["Every file is reviewed", "Findings are actionable"],
                "assigned_agent": "code_reviewer",
                "depends_on": ["build-greeter"],
            },
            {
                "key": "verify-greeter",
                "title": "Verify greeter script",
                "description": "Run the implementation in the sandbox and report evidence.",
                "acceptance_criteria": ["Script exits 0", "Prints the greeting"],
                "assigned_agent": "qa_engineer",
                "depends_on": ["build-greeter"],
            },
        ],
    }


def gate_qa_responses(
    criteria: Sequence[str] = ("Script exits 0", "Prints the greeting"),
) -> dict[str, dict[str, Any]]:
    """QA payload that passes the gate chain without needing a separate test
    file: it runs the submitted entrypoint in the sandbox and covers the
    implementation task's acceptance criteria. Tests that need another verdict
    (failed/blocked) override individual entries."""
    return {
        "plan": {
            "approach": "Run the submitted entrypoint inside the sandbox.",
            "test_files": [],
            "commands": [
                {
                    "argv": ["python", "hello.py"],
                    "purpose": "Run the submitted script end to end.",
                }
            ],
        },
        "report": {
            "title": "QA verification of the greeter script",
            "summary": (
                "The submitted script ran in the sandbox and the captured output "
                "demonstrates the acceptance criteria."
            ),
            "criteria_coverage": [
                {
                    "criterion": criterion,
                    "status": "covered",
                    "evidence": "`python hello.py` exited 0 in the sandbox.",
                }
                for criterion in criteria
            ],
            "recommendations": [],
            "residual_risks": ["Behaviour was verified only for the tested input."],
        },
    }


def invalid_plan_payload() -> dict[str, Any]:
    """Schema-valid but semantically invalid: unknown dependency key (drives
    the PM's semantic-validation repair loop, not the JSON-schema retry)."""
    payload = valid_plan_payload("Invalid plan.")
    payload["tasks"][0]["depends_on"] = ["nonexistent"]
    return payload


class FakePlanningGateway:
    """PM test double: scripted plan payloads per call, dispatched on the
    ``Node: plan`` marker. Call N gets payload N (last one repeats), so a
    script of [invalid, valid] simulates a successful repair retry."""

    provider = "fake"
    default_model = "fake-pm-model"

    def __init__(self, payloads: list[dict[str, Any]], *, fail_after: int | None = None) -> None:
        self._payloads = payloads
        self._fail_after = fail_after
        self.calls: list[str] = []

    async def complete(
        self,
        messages: Any,
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        user = messages[-1]["content"]
        node = user.rsplit("Node: ", 1)[1].strip()
        if self._fail_after is not None and len(self.calls) >= self._fail_after:
            raise RuntimeError(f"simulated crash at node {node}")
        index = min(len(self.calls), len(self._payloads) - 1)
        self.calls.append(node)
        return LLMResponse(
            content=json.dumps(self._payloads[index]), model=model or self.default_model
        )


class FakeOrchestrationStore:
    """In-memory ``OrchestrationStoreProtocol`` double for supervisor graph
    tests (no DB, no Redis). Mirrors the production store's idempotency
    semantics: plan revisions appended, not-yet-started tasks replaced on a
    replan, task status transitions with attempt tracking, one decision."""

    def __init__(
        self,
        *,
        max_retries: int = 1,
        datasets: list[dict[str, Any]] | None = None,
    ) -> None:
        self.workflow_id = uuid4()
        self.max_retries = max_retries
        self.datasets_list = list(datasets or [])
        self.plans: list[TaskPlan] = []
        self.tasks: dict[str, dict[str, Any]] = {}  # plan key -> mutable state
        self.task_order: list[str] = []
        self.events: list[tuple[str, dict[str, Any]]] = []
        self.decision: dict[str, Any] | None = None
        self.completed = False
        self.cancelled_reason: str | None = None
        self.failed_error: str | None = None
        self.final_reports: list[dict[str, Any]] = []
        self.artifact_names: list[str] = []
        self.gate_events: list[tuple[str, dict[str, Any]]] = []
        # Older attempts keep their artifacts as history (as the DB does).
        self.artifact_history: list[dict[str, Any]] = []

    # -- planning -------------------------------------------------------------

    async def persist_plan(self, plan: TaskPlan) -> int:
        self.plans.append(plan)
        revision = len(self.plans)
        if revision > 1:
            # Replan/edited plan: replace not-yet-started tasks.
            for key in [k for k, s in self.tasks.items() if s["status"] == "pending"]:
                del self.tasks[key]
                self.task_order.remove(key)
        for task in plan.tasks:
            self.tasks[task.key] = {
                "id": uuid4(),
                "title": task.title,
                "description": task.description,
                "acceptance_criteria": list(task.acceptance_criteria),
                "assigned_agent": task.assigned_agent,
                "depends_on": [
                    self.tasks[dep]["id"] for dep in task.depends_on if dep in self.tasks
                ],
                "status": "pending",
                "attempt": 0,
                "max_retries": self.max_retries,
            }
            if task.key not in self.task_order:
                self.task_order.append(task.key)
        self.events.append(("plan_created", {"revision": revision}))
        return revision

    async def ensure_plan_approval(self) -> UUID:
        self.events.append(("approval_requested", {"action": "plan_approval"}))
        return uuid4()

    async def ensure_escalation_approval(self, failed_summary: str) -> UUID:
        self.events.append(("approval_requested", {"action": "failure_escalation"}))
        self._escalation_summary = failed_summary
        return uuid4()

    async def get_resume_decision(
        self, approval_id: str | None = None
    ) -> dict[str, Any] | None:
        return self.decision

    async def reset_stale_running(self) -> int:
        reset = 0
        for state in self.tasks.values():
            if state["status"] == "running":
                state["status"] = "pending"
                reset += 1
        return reset

    # -- execution --------------------------------------------------------------

    async def load_tasks(self) -> list[TaskView]:
        return [
            TaskView(
                id=state["id"],
                title=state["title"],
                description=state["description"],
                acceptance_criteria=list(state["acceptance_criteria"]),
                assigned_agent=state["assigned_agent"],
                status=state["status"],
                depends_on=list(state["depends_on"]),
                attempt=state["attempt"],
                max_retries=state["max_retries"],
            )
            for key in self.task_order
            for state in [self.tasks[key]]
        ]

    async def datasets(self) -> list[dict[str, Any]]:
        return list(self.datasets_list)

    async def input_summaries(self, task_id: UUID) -> list[tuple[str, str]]:
        summaries: list[tuple[str, str]] = []
        for state in self.tasks.values():
            if state["id"] != task_id:
                continue
            for dep_id in state["depends_on"]:
                for other in self.tasks.values():
                    if other["id"] == dep_id and other["status"] == "done":
                        summaries.append((f"artifact:{dep_id}", f"summary of {other['title']}"))
        return summaries

    async def input_artifacts(self, task_id: UUID) -> list[dict[str, Any]]:
        """Mirror of the production store: dependency artifacts by reference,
        payload inlined only while the configured caps allow it. Only the
        producing task's latest attempt is included."""
        settings = get_settings()
        views: list[dict[str, Any]] = []
        remaining = settings.context_artifacts_max_chars
        for state in self.tasks.values():
            if state["id"] != task_id:
                continue
            for dep_id in state["depends_on"]:
                for other in self.tasks.values():
                    if other["id"] != dep_id or other["status"] != "done":
                        continue
                    for artifact in other.get("artifacts", []):
                        content = bounded_artifact_content(
                            artifact["content"],
                            max_chars=min(
                                settings.context_artifact_max_chars, remaining
                            ),
                        )
                        if content is not None:
                            remaining -= len(
                                json.dumps(content, ensure_ascii=False, default=str)
                            )
                        views.append({**artifact, "content": content})
        return views

    async def previous_outputs(self, task_id: UUID) -> list[dict[str, Any]]:
        """This task's own latest outputs (what a gate-driven revision starts
        from), bounded like dependency artifacts."""
        settings = get_settings()
        remaining = settings.context_artifacts_max_chars
        views: list[dict[str, Any]] = []
        for state in self.tasks.values():
            if state["id"] != task_id:
                continue
            for artifact in state.get("artifacts", []):
                content = bounded_artifact_content(
                    artifact["content"],
                    max_chars=min(settings.context_artifact_max_chars, remaining),
                )
                if content is not None:
                    remaining -= len(
                        json.dumps(content, ensure_ascii=False, default=str)
                    )
                views.append({**artifact, "content": content})
        return views

    async def gate_snapshot(self) -> GateSnapshot:
        """Current review/QA verdicts (per gate task attempt) + completed runs."""
        verdicts: list[GateVerdict] = []
        attempts: dict[str, int] = {}
        for key in self.task_order:
            state = self.tasks[key]
            if state["assigned_agent"] in ("code_reviewer", "qa_engineer"):
                for artifact in state.get("artifacts", []):
                    if artifact["kind"] not in ("review", "qa_report"):
                        continue
                    if artifact["version"] != state["attempt"]:
                        continue
                    report = (
                        artifact["content"]
                        if isinstance(artifact["content"], dict)
                        else {}
                    )
                    verdict = report.get("verdict")
                    verdicts.append(
                        GateVerdict(
                            task_id=state["id"],
                            agent=state["assigned_agent"],
                            attempt=state["attempt"],
                            status=state["status"],
                            verdict=verdict if isinstance(verdict, str) else None,
                            summary=artifact.get("summary") or "",
                            report=report,
                        )
                    )
            if state["assigned_agent"] == "software_engineer":
                attempts[str(state["id"])] = state.get("successful_runs", 0)
        return GateSnapshot(
            verdicts=tuple(verdicts), implementation_attempts=attempts
        )

    async def reopen_for_revision(self, task_ids: Sequence[UUID]) -> int:
        reopened = 0
        for state in self.tasks.values():
            if state["id"] in task_ids and state["status"] != "pending":
                state["status"] = "pending"
                reopened += 1
        return reopened

    async def record_gate_event(
        self, event_type: str, payload: dict[str, Any]
    ) -> None:
        self.gate_events.append((event_type, payload))
        self.events.append((event_type, payload))

    async def begin_task(self, task_id: UUID, agent: str) -> UUID:
        for state in self.tasks.values():
            if state["id"] == task_id:
                state["status"] = "running"
                state["attempt"] += 1
                state["agent_run_id"] = uuid4()
                self.events.append(("task_started", {"task": state["title"], "agent": agent}))
                return UUID(str(state["agent_run_id"]))
        raise LookupError(f"unknown task {task_id}")

    async def complete_task(
        self,
        task_id: UUID,
        agent_run_id: UUID,
        *,
        agent: str,
        outcome: Any,
        usage: dict[str, int],
    ) -> None:
        for state in self.tasks.values():
            if state["id"] == task_id:
                state["status"] = "done"
                state["successful_runs"] = state.get("successful_runs", 0) + 1
                for previous in state.get("artifacts", []):
                    self.artifact_history.append(previous)
                state["artifacts"] = [
                    {
                        "artifact_id": str(uuid4()),
                        "task_id": str(task_id),
                        "name": draft.name,
                        "kind": draft.kind,
                        "summary": draft.summary or outcome.summary,
                        "path": f"artifacts/{task_id}/{draft.name}",
                        "created_by": agent,
                        "version": state["attempt"],
                        "content": draft.content,
                    }
                    for draft in outcome.artifacts
                ]
                self.artifact_names.extend(draft.name for draft in outcome.artifacts)
                self.events.append(("task_completed", {"task": state["title"]}))
                return
        raise LookupError(f"unknown task {task_id}")

    async def fail_task(
        self, task_id: UUID, agent_run_id: UUID, *, agent: str, error: str
    ) -> str:
        for state in self.tasks.values():
            if state["id"] == task_id:
                retryable = can_retry(
                    TaskView(
                        id=state["id"],
                        title=state["title"],
                        description=state["description"],
                        attempt=state["attempt"],
                        max_retries=state["max_retries"],
                    )
                )
                state["status"] = "pending" if retryable else "failed"
                state["error"] = error
                self.events.append(
                    ("task_failed", {"task": state["title"], "retrying": retryable})
                )
                return "retrying" if retryable else "failed"
        raise LookupError(f"unknown task {task_id}")

    async def task_summaries(self) -> dict[str, list[dict[str, Any]]]:
        grouped: dict[str, list[dict[str, Any]]] = {"done": [], "failed": [], "pending": []}
        for key in self.task_order:
            state = self.tasks[key]
            entry: dict[str, Any] = {
                "title": state["title"],
                "agent": state["assigned_agent"],
                "attempt": state["attempt"],
            }
            if state["status"] == "done":
                grouped["done"].append(entry)
            elif state["status"] == "failed":
                entry["error"] = state.get("error", "")
                grouped["failed"].append(entry)
            else:
                grouped["pending"].append(entry)
        return grouped

    async def workflow_usage(self) -> dict[str, int]:
        return {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

    # -- outcomes -----------------------------------------------------------------

    async def write_final_report(self, report: dict[str, Any], *, summary: str) -> str:
        self.final_reports.append(report)
        return f"artifacts/{self.workflow_id}/final_report.json"

    async def mark_running(self) -> None:
        self.events.append(("workflow_resumed", {}))

    async def mark_completed(self) -> None:
        self.completed = True
        self.events.append(("research_completed", {}))

    async def mark_cancelled(self, reason: str) -> None:
        self.cancelled_reason = reason
        self.events.append(("workflow_cancelled", {"reason": reason}))

    async def mark_failed(self, error: str) -> None:
        self.failed_error = error
        self.events.append(("research_failed", {"error": error}))


class FakeSandboxClient:
    """In-memory double for ``SandboxClient``: records every spec, returns
    canned results in order (the last one repeats — fix loops run more than
    once). Matches the production client's async surface exactly.

    ``workspace_snapshots`` captures the workspace *contents as the sandbox
    received them* (one entry per ``run`` call, ``None`` when no workspace was
    mounted). Snapshots are taken during ``run`` on purpose: the caller owns an
    ephemeral directory and deletes it when the execution returns, so reading
    the path afterwards observes nothing."""

    def __init__(
        self,
        results: SandboxResult | Sequence[SandboxResult] | None = None,
    ) -> None:
        if results is None:
            canned: list[SandboxResult] = [
                SandboxResult(exit_code=0, stdout="", stderr="", timed_out=False, duration_ms=1)
            ]
        elif isinstance(results, SandboxResult):
            canned = [results]
        else:
            canned = list(results)
        self._results = canned
        self._next = 0
        self.specs: list[SandboxSpec] = []
        self.workspace_snapshots: list[dict[str, str] | None] = []
        self.closed = False

    async def run(self, spec: SandboxSpec) -> SandboxResult:
        self.specs.append(spec)
        self.workspace_snapshots.append(self._snapshot(spec.workspace))
        if self._next < len(self._results):
            result = self._results[self._next]
            self._next += 1
            return result
        return self._results[-1]

    @staticmethod
    def _snapshot(workspace: Path | None) -> dict[str, str] | None:
        """Map of ``posix relative path -> text content`` at execution time."""
        if workspace is None or not workspace.is_dir():
            return None
        return {
            path.relative_to(workspace).as_posix(): path.read_text(
                encoding="utf-8", errors="replace"
            )
            for path in sorted(workspace.rglob("*"))
            if path.is_file()
        }

    def close(self) -> None:
        self.closed = True
