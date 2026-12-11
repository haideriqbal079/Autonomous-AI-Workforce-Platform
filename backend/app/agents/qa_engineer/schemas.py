"""Typed outputs of the QA Engineer graph (docs/ARCHITECTURE.md §3/§5).

Anti-fabrication is the whole point of this module: the QA agent verifies
another agent's work, so **nothing it reports about execution may come from the
model**. Concretely:

- command results (exit codes, timeouts, captured output) are recorded from the
  real ``SandboxResult`` (``graph.execute_node``);
- test counts are *parsed* from the captured output, or fall back to
  command-level counts — never invented (``summarize_tests``);
- the verdict is derived in code from those results and the acceptance
  criteria (``derive_verdict``), so a "passed" verdict cannot be narrated into
  existence and an unexecuted run can never pass.

Command safety is enforced structurally: commands are argv arrays that must
start with a Python interpreter, may not use ``-c`` (QA never authors code
inline), and may not reference absolute paths, parent directories, shell
metacharacters or the package installer.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.agents.shared.tasks import (
    coerce_argv,
    coerce_text_list,
    validate_artifact_name,
)

QaVerdict = Literal["passed", "failed", "blocked"]
CriterionStatus = Literal["covered", "partial", "not_covered"]

MAX_COMMANDS = 4
MAX_ARGV = 8
MAX_ARG_CHARS = 200
ALLOWED_INTERPRETERS: tuple[str, ...] = ("python", "python3")
FORBIDDEN_ARG_FRAGMENTS: tuple[str, ...] = (
    ";",
    "&&",
    "||",
    "|",
    "`",
    "$(",
    ">",
    "<",
    "\n",
    "\r",
)
_ABSOLUTE_PATH = re.compile(r"^(?:[/\\]|[A-Za-z]:[\\/])")
_RAN_TESTS = re.compile(r"Ran (\d+) tests?")
_UNITTEST_COUNTS = re.compile(r"(failures|errors)=(\d+)")


class SubmissionFile(BaseModel):
    """One implementation file handed over for verification."""

    name: str = Field(min_length=1)
    content: str = Field(min_length=1)

    @field_validator("name")
    @classmethod
    def _plain_name(cls, value: str) -> str:
        return validate_artifact_name(value)


class VerificationCommand(BaseModel):
    """One sandboxed verification command. ``argv`` is never a shell string."""

    argv: list[str] = Field(min_length=1, max_length=MAX_ARGV)
    purpose: str = Field(min_length=1, max_length=500)

    @field_validator("argv", mode="before")
    @classmethod
    def _argv_list(cls, value: object) -> object:
        return coerce_argv(value)

    @field_validator("argv")
    @classmethod
    def _sandbox_safe(cls, value: list[str]) -> list[str]:
        if value[0] not in ALLOWED_INTERPRETERS:
            raise ValueError(
                f"command must start with one of {ALLOWED_INTERPRETERS}, got {value[0]!r}"
            )
        for arg in value[1:]:
            if not arg:
                raise ValueError("command arguments must not be empty")
            if len(arg) > MAX_ARG_CHARS:
                raise ValueError("command argument is too long")
            if any(fragment in arg for fragment in FORBIDDEN_ARG_FRAGMENTS):
                raise ValueError(f"shell metacharacters are not allowed in {arg!r}")
            if _ABSOLUTE_PATH.match(arg):
                raise ValueError(f"absolute paths are not allowed in {arg!r}")
            if ".." in arg.replace("\\", "/").split("/"):
                raise ValueError(f"parent-directory paths are not allowed in {arg!r}")
            # ``python -c`` would let the reviewer author code inline: QA only
            # runs code that is part of the submission.
            if arg == "-c":
                raise ValueError("-c is not allowed: QA never authors code inline")
            if arg in ("pip", "pip3"):
                raise ValueError("package installation is not available in the sandbox")
        return value


class TestPlan(BaseModel):
    """Node 1 output: what QA intends to run (no results, no verdict)."""

    approach: str = Field(min_length=1, max_length=2000)
    test_files: list[str] = Field(default_factory=list, max_length=10)
    commands: list[VerificationCommand] = Field(default_factory=list, max_length=MAX_COMMANDS)

    @field_validator("test_files", mode="before")
    @classmethod
    def _test_files_list(cls, value: object) -> object:
        return coerce_text_list(value)


class CriterionCoverage(BaseModel):
    """How one acceptance criterion was (not) verified by the executed runs."""

    criterion: str = Field(min_length=1, max_length=1000)
    status: CriterionStatus
    evidence: str = Field(min_length=1, max_length=2000)


class QaNarrative(BaseModel):
    """Node 2 output: readable framing. The verdict stays in code."""

    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1)
    criteria_coverage: list[CriterionCoverage] = Field(
        default_factory=list, max_length=20
    )
    recommendations: list[str] = Field(default_factory=list, max_length=10)
    residual_risks: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("recommendations", "residual_risks", mode="before")
    @classmethod
    def _text_lists(cls, value: object) -> object:
        return coerce_text_list(value)


def summarize_tests(executions: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Count tests from captured output, falling back to command counts.

    ``unittest`` prints a stable ``Ran N tests`` summary (to stderr) plus either
    ``OK`` or ``FAILED (failures=x, errors=y)``, so real test counts are
    recoverable when every command is a unittest invocation. Mixed or
    non-unittest commands fall back to "one command = one test", which is
    honest about what the numbers mean (``counts_source``).
    """
    if not executions:
        return {
            "tests_executed": 0,
            "tests_passed": 0,
            "tests_failed": 0,
            "counts_source": "commands",
        }
    parsed = [_parse_unittest(execution) for execution in executions]
    if all(item is not None for item in parsed):
        executed = sum(item["ran"] for item in parsed if item is not None)
        failed = sum(item["failed"] for item in parsed if item is not None)
        return {
            "tests_executed": executed,
            "tests_passed": executed - failed,
            "tests_failed": failed,
            "counts_source": "unittest_output",
        }
    passed = sum(
        1
        for execution in executions
        if not execution.get("timed_out") and execution.get("exit_code") == 0
    )
    return {
        "tests_executed": len(executions),
        "tests_passed": passed,
        "tests_failed": len(executions) - passed,
        "counts_source": "commands",
    }


def _parse_unittest(execution: dict[str, Any]) -> dict[str, int] | None:
    text = f"{execution.get('stderr') or ''}\n{execution.get('stdout') or ''}"
    ran = _RAN_TESTS.search(text)
    if ran is None:
        return None
    total = int(ran.group(1))
    if execution.get("timed_out"):
        # The run never produced a verdict: nothing from it can count as passed.
        return {"ran": total, "failed": total}
    broken = sum(int(count) for _, count in _UNITTEST_COUNTS.findall(text))
    if execution.get("exit_code") == 0 and "FAILED" not in text:
        return {"ran": total, "failed": 0}
    return {"ran": total, "failed": min(total, broken) if broken else total}


def derive_verdict(
    *,
    executions: Sequence[dict[str, Any]],
    infrastructure_errors: Sequence[str],
    coverage: Sequence[dict[str, Any]],
) -> QaVerdict:
    """Verdict precedence: blocked > failed > passed.

    ``blocked`` means "verification could not be completed" (sandbox
    unreachable, no tests to run, or executed tests that do not cover the
    acceptance criteria). ``failed`` means verification ran and found a
    genuine failure. ``passed`` requires both: every command succeeded *and*
    every acceptance criterion is covered by the evidence.
    """
    if infrastructure_errors:
        return "blocked"
    if not executions:
        return "blocked"
    if any(
        execution.get("timed_out") or execution.get("exit_code") != 0
        for execution in executions
    ):
        return "failed"
    if any(item.get("status") != "covered" for item in coverage):
        return "blocked"
    return "passed"


def align_coverage(
    criteria: Sequence[str],
    reported: Sequence[CriterionCoverage],
    *,
    executed: bool,
) -> list[dict[str, str]]:
    """One entry per task criterion, in task order, never invented.

    The model may only speak about criteria it was given; anything missing is
    ``not_covered``, and criteria are never added. With no executed command,
    no criterion can be covered — the evidence would be imaginary.
    """
    by_criterion = {item.criterion.strip().casefold(): item for item in reported}
    aligned: list[dict[str, str]] = []
    for criterion in criteria:
        item = by_criterion.get(criterion.strip().casefold())
        if not executed:
            aligned.append(
                {
                    "criterion": criterion,
                    "status": "not_covered",
                    "evidence": "No verification command was executed.",
                }
            )
        elif item is None:
            aligned.append(
                {
                    "criterion": criterion,
                    "status": "not_covered",
                    "evidence": "Not evaluated by the QA run.",
                }
            )
        else:
            aligned.append(
                {
                    "criterion": criterion,
                    "status": item.status,
                    "evidence": item.evidence,
                }
            )
    return aligned
