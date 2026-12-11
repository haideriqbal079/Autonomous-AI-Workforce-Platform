"""Mandatory review/QA gates and the bounded revision policy.

Pure logic: no DB, no LLM, no side effects. Inputs are ``TaskView``
snapshots plus the verdict snapshot the store reads back from the current
review/QA artifacts; the output is one :class:`ImplementationGate` per
implementation task describing whether delivery is allowed and which action
the orchestrator must take.

Gate association is structural (ARCHITECTURE §5): an implementation's gates
are the ``code_reviewer`` and ``qa_engineer`` tasks that depend **directly**
on it. Plans are validated to guarantee exactly one of each, so a workflow
with several implementations keeps several independent gate chains and no
global reviewer/QA verdict can stand in for another implementation's.

States (per implementation task):

- ``in_progress`` — a gate task has not produced a verdict yet.
- ``revision`` — a gate asked for changes and the revision budget allows it.
- ``passed`` — review approved **and** QA passed, both for the current
  implementation attempt.
- ``blocked`` — verification cannot be completed (review/QA task failed, no
  usable verdict, missing/ambiguous gate tasks, QA ``blocked``) or the
  revision limit is exhausted. Blocked is never turned into a code revision:
  it escalates to a human.
- ``task_failed`` — the implementation itself failed; the existing retry →
  replan → escalate policy owns that, so the gate takes no action.

Freshness (ARCHITECTURE §5): a verdict only counts when its artifact belongs
to the gate task's current attempt *and* it records the implementation round
it judged (``implementation_rounds``, stamped in code by the agent). A
verdict produced before a newer implementation therefore can never approve
that newer implementation.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from app.agents.orchestrator.scheduler import (
    DONE,
    FAILED,
    PENDING,
    SUPERSEDED,
    TaskView,
)

IMPLEMENTATION_AGENT = "software_engineer"
REVIEW_AGENT = "code_reviewer"
VERIFICATION_AGENT = "qa_engineer"

GATE_IN_PROGRESS = "in_progress"
GATE_REVISION = "revision"
GATE_PASSED = "passed"
GATE_BLOCKED = "blocked"
GATE_TASK_FAILED = "task_failed"

# Review verdicts that do not block delivery (``approved_with_suggestions``
# has no blocking findings by contract). Anything else is not an approval.
APPROVING_VERDICTS = frozenset({"approved", "approved_with_suggestions"})
REVISION_VERDICT = "changes_requested"
QA_REVISION_VERDICT = "failed"

MAX_FEEDBACK_ITEMS = 8
MAX_FEEDBACK_CHARS = 1200
MAX_FAILING_COMMANDS = 4


@dataclass(frozen=True)
class GateVerdict:
    """One gate task's verdict for its current attempt (from its artifact)."""

    task_id: UUID
    agent: str
    attempt: int
    status: str
    verdict: str | None
    summary: str
    report: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class GateSnapshot:
    """What the store reads back for gate evaluation (runtime only)."""

    verdicts: tuple[GateVerdict, ...] = ()
    # Implementation task id (as str) -> completed implementations (successful
    # agent runs). Revisions used = completed - 1, derived in the DB so the
    # count survives any interruption.
    implementation_attempts: Mapping[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class ImplementationGate:
    """The gate state of one implementation task."""

    implementation: TaskView
    review_task: TaskView | None
    verification_task: TaskView | None
    review: GateVerdict | None
    verification: GateVerdict | None
    review_passed: bool
    verification_passed: bool
    state: str
    reason: str
    revision: int
    feedback: tuple[dict[str, Any], ...] = ()

    @property
    def passed(self) -> bool:
        return self.state == GATE_PASSED

    @property
    def blocked(self) -> bool:
        return self.state == GATE_BLOCKED

    def gate_task_ids(self) -> set[UUID]:
        return {
            task.id
            for task in (self.review_task, self.verification_task)
            if task is not None
        }

    def to_state(self) -> dict[str, Any]:
        """Checkpoint-safe projection (plain JSON types, ids as strings)."""
        return {
            "task_id": str(self.implementation.id),
            "title": self.implementation.title,
            "attempt": self.implementation.attempt,
            "state": self.state,
            "reason": self.reason,
            "revision": self.revision,
            "review_task_id": (
                str(self.review_task.id) if self.review_task is not None else None
            ),
            "verification_task_id": (
                str(self.verification_task.id)
                if self.verification_task is not None
                else None
            ),
            "review_verdict": self.review.verdict if self.review else None,
            "verification_verdict": (
                self.verification.verdict if self.verification else None
            ),
            "feedback_sources": [item.get("source") for item in self.feedback],
        }


def evaluate_gates(
    tasks: Sequence[TaskView],
    snapshot: GateSnapshot,
    *,
    revision_limit: int,
) -> list[ImplementationGate]:
    """One gate per implementation task, in task order."""
    verdicts = {verdict.task_id: verdict for verdict in snapshot.verdicts}
    attempts = {
        str(task_id): int(count)
        for task_id, count in snapshot.implementation_attempts.items()
    }
    gates: list[ImplementationGate] = []
    for implementation in tasks:
        if implementation.assigned_agent != IMPLEMENTATION_AGENT:
            continue
        if implementation.status == SUPERSEDED:
            # Replaced by a newer plan revision: no gate applies to old work.
            continue
        reviews = _gate_tasks(tasks, implementation, REVIEW_AGENT)
        verifications = _gate_tasks(tasks, implementation, VERIFICATION_AGENT)
        review_task = reviews[0] if len(reviews) == 1 else None
        verification_task = verifications[0] if len(verifications) == 1 else None
        review = _verdict_for(review_task, verdicts) if review_task else None
        verification = (
            _verdict_for(verification_task, verdicts) if verification_task else None
        )
        revisions = max(0, attempts.get(str(implementation.id), 1) - 1)
        gate = _evaluate_one(
            implementation,
            review_task=review_task,
            verification_task=verification_task,
            review=review,
            verification=verification,
            review_problem=_gate_problem(reviews, REVIEW_AGENT),
            verification_problem=_gate_problem(verifications, VERIFICATION_AGENT),
            revisions=revisions,
            revision_limit=revision_limit,
        )
        gates.append(gate)
    return gates


def _gate_tasks(
    tasks: Sequence[TaskView], implementation: TaskView, agent: str
) -> list[TaskView]:
    return [
        task
        for task in tasks
        if task.assigned_agent == agent
        and task.status != SUPERSEDED
        and implementation.id in task.depends_on
    ]


def _gate_problem(tasks: Sequence[TaskView], agent: str) -> str | None:
    if not tasks:
        return f"no {agent} task depends on this implementation (the gate is mandatory)"
    if len(tasks) > 1:
        return (
            f"{len(tasks)} {agent} tasks depend on this implementation; "
            "the gate association is ambiguous"
        )
    return None


def _verdict_for(
    task: TaskView | None, verdicts: Mapping[UUID, GateVerdict]
) -> GateVerdict | None:
    """The verdict artifact of the task's **current attempt**, if any."""
    if task is None:
        return None
    verdict = verdicts.get(task.id)
    if verdict is None or verdict.attempt != task.attempt:
        return None
    return verdict


def _covers_current_round(verdict: GateVerdict, implementation: TaskView) -> bool:
    """Did this verdict actually judge the implementation's current attempt?"""
    rounds = verdict.report.get("implementation_rounds")
    if not isinstance(rounds, list):
        return False
    for entry in rounds:
        if not isinstance(entry, dict):
            continue
        if (
            str(entry.get("task_id")) == str(implementation.id)
            and entry.get("attempt") == implementation.attempt
        ):
            return True
    return False


def _evaluate_one(
    implementation: TaskView,
    *,
    review_task: TaskView | None,
    verification_task: TaskView | None,
    review: GateVerdict | None,
    verification: GateVerdict | None,
    review_problem: str | None,
    verification_problem: str | None,
    revisions: int,
    revision_limit: int,
) -> ImplementationGate:
    def gate(
        state: str,
        reason: str,
        *,
        review_passed: bool = False,
        verification_passed: bool = False,
        feedback: tuple[dict[str, Any], ...] = (),
    ) -> ImplementationGate:
        return ImplementationGate(
            implementation=implementation,
            review_task=review_task,
            verification_task=verification_task,
            review=review,
            verification=verification,
            review_passed=review_passed,
            verification_passed=verification_passed,
            state=state,
            reason=reason,
            revision=revisions,
            feedback=feedback,
        )

    if implementation.status == FAILED:
        # Owned by the existing retry → replan → escalation policy.
        return gate(GATE_TASK_FAILED, "the implementation task failed")

    if review_problem is not None or verification_problem is not None:
        return gate(
            GATE_BLOCKED,
            review_problem or verification_problem or "gate tasks are missing",
        )

    review_state, review_reason = _review_outcome(review_task, review, implementation)
    if review_state == GATE_BLOCKED:
        return gate(GATE_BLOCKED, review_reason)
    if review_state == GATE_IN_PROGRESS:
        return gate(GATE_IN_PROGRESS, review_reason)
    if review_state == GATE_REVISION:
        return _revision_gate(
            gate,
            tasks_feedback=(review,) if review is not None else (),
            revisions=revisions,
            revision_limit=revision_limit,
            reason=review_reason,
        )

    verification_state, verification_reason = _verification_outcome(
        verification_task, verification, implementation
    )
    if verification_state == GATE_PASSED:
        return gate(
            GATE_PASSED,
            "the code review approved the implementation and QA passed its tests",
            review_passed=True,
            verification_passed=True,
        )
    if verification_state in (GATE_BLOCKED, GATE_IN_PROGRESS):
        return gate(
            verification_state,
            verification_reason,
            review_passed=True,
        )
    # QA asked for changes: a revision, bounded like the review path.
    return _revision_gate(
        gate,
        tasks_feedback=(verification,) if verification is not None else (),
        revisions=revisions,
        revision_limit=revision_limit,
        reason=verification_reason,
        review_passed=True,
    )


def _revision_gate(
    gate: Callable[..., ImplementationGate],
    *,
    tasks_feedback: Sequence[GateVerdict | None],
    revisions: int,
    revision_limit: int,
    reason: str,
    review_passed: bool = False,
) -> ImplementationGate:
    if revisions >= revision_limit:
        return gate(
            GATE_BLOCKED,
            f"{reason}; the revision limit is exhausted "
            f"({revisions} of {revision_limit} used) — human intervention required",
            review_passed=review_passed,
        )
    feedback = _build_feedback(
        [verdict for verdict in tasks_feedback if verdict is not None],
        revision=revisions + 1,
    )
    return gate(
        GATE_REVISION,
        f"{reason} (revision {revisions + 1} of {revision_limit})",
        review_passed=review_passed,
        feedback=feedback,
    )


def _review_outcome(
    review_task: TaskView | None,
    review: GateVerdict | None,
    implementation: TaskView,
) -> tuple[str, str]:
    if review_task is None:
        return GATE_BLOCKED, "no code review gate task"
    if review_task.status == FAILED:
        return GATE_BLOCKED, "the code review could not be completed"
    if review_task.status != DONE:
        return GATE_IN_PROGRESS, "awaiting the code review verdict"
    if review is None:
        return (
            GATE_BLOCKED,
            "the code review produced no verdict for the current implementation",
        )
    if not _covers_current_round(review, implementation):
        return (
            GATE_BLOCKED,
            "the code review verdict predates the current implementation",
        )
    if review.verdict in APPROVING_VERDICTS:
        return GATE_PASSED, f"review verdict {review.verdict}"
    if review.verdict == REVISION_VERDICT:
        return GATE_REVISION, "the code review requests changes"
    return GATE_BLOCKED, f"review verdict {review.verdict!r} is not actionable"


def _verification_outcome(
    verification_task: TaskView | None,
    verification: GateVerdict | None,
    implementation: TaskView,
) -> tuple[str, str]:
    if verification_task is None:
        return GATE_BLOCKED, "no QA gate task"
    if verification_task.status == FAILED:
        return GATE_BLOCKED, "QA could not execute"
    if verification_task.status != DONE:
        return GATE_IN_PROGRESS, "awaiting the QA verdict"
    if verification is None:
        return (
            GATE_BLOCKED,
            "QA produced no verdict for the current implementation",
        )
    if not _covers_current_round(verification, implementation):
        return GATE_BLOCKED, "the QA verdict predates the current implementation"
    if verification.verdict == "passed":
        return GATE_PASSED, "QA passed"
    if verification.verdict == QA_REVISION_VERDICT:
        return GATE_REVISION, "QA failed the implementation's tests"
    if verification.verdict == "blocked":
        return GATE_BLOCKED, "QA could not verify the implementation"
    return GATE_BLOCKED, f"QA verdict {verification.verdict!r} is not actionable"


def _build_feedback(
    verdicts: Sequence[GateVerdict], *, revision: int
) -> tuple[dict[str, Any], ...]:
    """Bounded, agent-facing findings from the verdicts that asked for changes."""
    entries: list[dict[str, Any]] = []
    for verdict in verdicts:
        report = verdict.report or {}
        source = "review" if verdict.agent == REVIEW_AGENT else "qa"
        entry: dict[str, Any] = {
            "source": source,
            "verdict": verdict.verdict,
            "summary": _clip(str(report.get("summary") or verdict.summary)),
            "revision": revision,
        }
        if source == "review":
            findings = [
                finding
                for finding in _as_list(report.get("findings"))
                if isinstance(finding, dict) and finding.get("severity") == "blocking"
            ]
            entry["findings"] = [
                {
                    "file": finding.get("file"),
                    "line": finding.get("line"),
                    "category": finding.get("category"),
                    "issue": _clip(str(finding.get("issue") or "")),
                    "recommendation": _clip(
                        str(finding.get("recommendation") or "")
                    ),
                }
                for finding in findings[:MAX_FEEDBACK_ITEMS]
            ]
        else:
            entry["recommendations"] = [
                _clip(str(item))
                for item in _as_list(report.get("recommendations"))[
                    :MAX_FEEDBACK_ITEMS
                ]
                if str(item).strip()
            ]
            entry["uncovered_criteria"] = [
                {
                    "criterion": str(item.get("criterion") or "")[:500],
                    "evidence": _clip(str(item.get("evidence") or "")),
                }
                for item in _as_list(report.get("criteria"))[:MAX_FEEDBACK_ITEMS]
                if isinstance(item, dict) and item.get("status") != "covered"
            ]
            entry["failing_commands"] = [
                {
                    "argv": [str(arg) for arg in _as_list(command.get("argv"))],
                    "exit_code": command.get("exit_code"),
                    "timed_out": bool(command.get("timed_out")),
                    "stderr": _clip(str(command.get("stderr") or "")),
                }
                for command in _as_list(report.get("commands"))[
                    :MAX_FAILING_COMMANDS
                ]
                if isinstance(command, dict)
                and (command.get("timed_out") or command.get("exit_code") != 0)
            ]
        entries.append(entry)
    return tuple(entries)


def _as_list(value: Any) -> list[Any]:
    """Untrusted artifact fields are only iterated when they really are lists."""
    return list(value) if isinstance(value, list) else []


def feedback_for(
    tasks: Sequence[TaskView],
    snapshot: GateSnapshot,
    implementation_id: UUID,
) -> list[dict[str, Any]]:
    """Findings that should drive the next revision of this implementation.

    Read from the gate tasks' current artifacts (not from checkpoint state), so
    a revision keeps its feedback across an interruption. Returns an empty list
    when no gate is currently asking for changes.
    """
    implementation = next(
        (task for task in tasks if task.id == implementation_id), None
    )
    if implementation is None:
        return []
    verdicts = {verdict.task_id: verdict for verdict in snapshot.verdicts}
    actionable: list[GateVerdict] = []
    for gate_task in tasks:
        if (
            gate_task.assigned_agent not in (REVIEW_AGENT, VERIFICATION_AGENT)
            or gate_task.status == SUPERSEDED
            or implementation.id not in gate_task.depends_on
        ):
            continue
        verdict = _verdict_for(gate_task, verdicts)
        if verdict is None:
            continue
        if verdict.verdict in (REVISION_VERDICT, QA_REVISION_VERDICT):
            actionable.append(verdict)
    if not actionable:
        return []
    revisions = max(
        0, int(snapshot.implementation_attempts.get(str(implementation.id), 1)) - 1
    )
    return list(_build_feedback(actionable, revision=revisions + 1))


def held_tasks(
    tasks: Sequence[TaskView], gates: Sequence[ImplementationGate]
) -> dict[UUID, str]:
    """Ready tasks that must wait for a gate before they are dispatched.

    - a QA task never runs before its implementation's review has passed
      (QA independently verifies approved work, in that order);
    - any other task consuming an implementation waits until both gates pass,
      so unapproved code is never built upon or delivered.
    """
    holds: dict[UUID, str] = {}
    gate_ids = {task_id for gate in gates for task_id in gate.gate_task_ids()}
    for gate in gates:
        implementation = gate.implementation
        if implementation.status != DONE:
            continue
        if (
            gate.verification_task is not None
            and gate.review_task is not None
            and not gate.review_passed
            and gate.verification_task.status == PENDING
        ):
            holds[gate.verification_task.id] = (
                "QA waits for the code review verdict"
            )
        if not gate.passed:
            for task in tasks:
                if implementation.id in task.depends_on and task.id not in gate_ids:
                    holds[task.id] = (
                        "downstream of an implementation that has not passed its gates"
                    )
    return holds


def blocked_gates(
    gate_state: Mapping[str, Mapping[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Blocked gates from the checkpoint-safe snapshot (escalation input)."""
    if not gate_state:
        return []
    return [
        dict(gate)
        for gate in gate_state.values()
        if gate.get("state") == GATE_BLOCKED
    ]


def unsatisfied_gates(
    gate_state: Mapping[str, Mapping[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Gates that have not passed (used to refuse a 'verified' delivery)."""
    if not gate_state:
        return []
    return [
        dict(gate)
        for gate in gate_state.values()
        if gate.get("state") != GATE_PASSED
    ]


def _clip(text: str, *, limit: int = MAX_FEEDBACK_CHARS) -> str:
    if len(text) <= limit:
        return text
    return f"{text[:limit]}\n... [truncated]"
