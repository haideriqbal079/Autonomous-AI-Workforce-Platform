"""Test doubles shared across unit and integration tests."""

import json
from typing import Any
from uuid import UUID, uuid4

from app.agents.orchestrator.scheduler import TaskView, can_retry
from app.agents.project_manager.schemas import TaskPlan
from app.integrations.llm_gateway import LLMResponse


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
        self.max_tokens[node] = max_tokens or 0
        return LLMResponse(
            content=json.dumps(self._payload[node]), model=model or self.default_model
        )


class FakeLlmCallSink:
    """In-memory ``LlmCallSink``: collects records without a database."""

    def __init__(self) -> None:
        self.records: list[Any] = []

    async def record(self, record: Any) -> None:
        self.records.append(record)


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

    def __init__(self, *, max_retries: int = 1) -> None:
        self.workflow_id = uuid4()
        self.max_retries = max_retries
        self.plans: list[TaskPlan] = []
        self.tasks: dict[str, dict[str, Any]] = {}  # plan key -> mutable state
        self.task_order: list[str] = []
        self.events: list[tuple[str, dict[str, Any]]] = []
        self.decision: dict[str, Any] | None = None
        self.completed = False
        self.cancelled_reason: str | None = None
        self.failed_error: str | None = None
        self.final_reports: list[dict[str, Any]] = []
        self.artifact_paths: list[str] = []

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

    async def get_resume_decision(self) -> dict[str, Any] | None:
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
        report: Any,
        artifact_path: str,
        usage: dict[str, int],
    ) -> None:
        for state in self.tasks.values():
            if state["id"] == task_id:
                state["status"] = "done"
                self.artifact_paths.append(artifact_path)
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
