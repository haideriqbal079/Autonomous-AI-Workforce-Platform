"""LangGraph definition of the QA Engineer.

Three nodes, two LLM calls, N sandboxed command runs (never on the host):

    plan → execute → report

``plan`` picks verification commands (validated in code: Python interpreter
only, no ``-c``, no absolute/parent paths, no shell metacharacters, every
referenced file must be part of the submission). ``execute`` writes the
submission into a fresh temporary workspace and runs each command through
``SandboxClient``, recording the real exit code, timeout flag and captured
output — the only execution evidence that ever reaches the report. ``report``
writes the readable frame, while **test counts, acceptance-criteria alignment
and the verdict are computed in code** from those results.

The Software Engineer's self-reported execution is carried into the prompt as
``claimed_evidence`` under an UNVERIFIED marker: QA must not trust it, and it is
never propagated into the QA artifact's evidence section.
"""

from __future__ import annotations

import json
import logging
import tempfile
from functools import partial
from pathlib import Path
from typing import Any, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agents.qa_engineer import prompts
from app.agents.qa_engineer.schemas import (
    QaNarrative,
    SubmissionFile,
    TestPlan,
    VerificationCommand,
    align_coverage,
    derive_verdict,
    summarize_tests,
)
from app.agents.shared.base import BaseAgent
from app.core.logging import log_extra
from app.integrations.sandbox import SandboxError, SandboxSpec

logger = logging.getLogger(__name__)

NODE_MAX_TOKENS = {
    "plan": 3000,
    "report": 4000,
}

# Captured output is byte-capped by the sandbox already; this is the (smaller)
# per-stream slice used inside the report prompt.
PROMPT_OUTPUT_CHARS = 3000

QA_LIMITATIONS = (
    "The verdict reflects only the commands that actually ran inside the "
    "sandbox; nothing else was executed.",
    "The sandbox has no network access and only the standard library, so tests "
    "requiring either cannot run and are not evidence.",
    "Captured stdout/stderr are byte-capped and may be truncated.",
)


class QaState(TypedDict, total=False):
    """Graph state: validated Pydantic objects + code-assembled evidence."""

    instruction: str
    supplied_context: str
    criteria: list[str]
    files: list[SubmissionFile]
    claimed_evidence: list[dict[str, Any]]
    plan: TestPlan
    executions: list[dict[str, Any]]
    infrastructure_errors: list[str]
    rejected_commands: list[dict[str, Any]]
    unknown_test_files: list[str]
    report: dict[str, Any]


StateUpdate = QaState  # total=False: any subset is a valid partial update


def _missing_references(argv: list[str], known: set[str]) -> list[str]:
    """Submission files a command references but the submission does not have."""
    missing = [
        arg
        for arg in argv
        if arg.endswith(".py")
        and "*" not in arg
        and "?" not in arg
        and arg not in known
    ]
    if "-m" in argv:
        index = argv.index("-m")
        runner = argv[index + 1] if index + 1 < len(argv) else ""
        if runner in ("unittest", "pytest"):
            for arg in argv[index + 2 :]:
                if arg.startswith("-") or arg in ("discover",) or "*" in arg or "?" in arg:
                    continue
                if f"{arg.replace('.', '/')}.py" not in known:
                    missing.append(arg)
    return missing


async def plan_node(state: QaState, agent: BaseAgent) -> StateUpdate:
    """Choose verification commands; reject anything the submission cannot back."""
    known = {file.name for file in state["files"]}
    plan = await agent.complete_structured(
        node="plan",
        system=prompts.SYSTEM_PROMPT,
        user=prompts.plan_prompt(
            state["instruction"],
            _json(state["criteria"]),
            _json(
                {
                    "files": [file.model_dump() for file in state["files"]],
                    "software_engineer_claims": state.get("claimed_evidence", []),
                }
            ),
        ),
        schema=TestPlan,
        max_tokens=NODE_MAX_TOKENS["plan"],
    )
    # A command may only reference files QA was actually given.
    accepted = []
    rejected: list[dict[str, Any]] = []
    for command in plan.commands:
        missing = _missing_references(command.argv, known)
        if missing:
            rejected.append(
                {
                    "argv": list(command.argv),
                    "reason": f"references files absent from the submission: {missing}",
                }
            )
            continue
        accepted.append(command)
    unknown_tests = [name for name in plan.test_files if name not in known]
    plan = plan.model_copy(
        update={
            "commands": accepted,
            "test_files": [name for name in plan.test_files if name in known],
        }
    )
    if rejected or unknown_tests:
        logger.warning(
            "qa plan referenced files it was not given; dropped",
            extra=log_extra(
                agent=agent.name,
                node="plan",
                rejected=len(rejected),
                unknown_test_files=len(unknown_tests),
            ),
        )
    logger.info(
        "qa node complete",
        extra=log_extra(
            agent=agent.name,
            node="plan",
            commands=len(accepted),
            test_files=len(plan.test_files),
        ),
    )
    return {
        "plan": plan,
        "rejected_commands": rejected,
        "unknown_test_files": unknown_tests,
    }


async def execute_node(state: QaState, agent: Any) -> StateUpdate:
    """Run the planned commands in the sandbox and record real evidence.

    Sandbox *infrastructure* failures (Docker unreachable, image missing) are
    recorded per command instead of raising: QA's honest answer to "I could not
    verify" is the ``blocked`` verdict, which the workflow gate can refuse —
    see ``derive_verdict``. A failing program is a test result, not an infra
    failure.
    """
    from app.agents.qa_engineer.agent import QaEngineerAgent

    assert isinstance(agent, QaEngineerAgent)
    plan = state["plan"]

    # If the LLM plan produced no commands, generate fallback commands to run
    # the submission's Python files directly. This ensures QA always attempts
    # verification when code is present, rather than reporting "blocked" with
    # zero executions.
    commands = list(plan.commands)
    if not commands:
        for file in state["files"]:
            if file.name.startswith("test_") or file.name.endswith("_test.py"):
                commands.append(
                    VerificationCommand(
                        argv=["python", file.name],
                        purpose=f"Run {file.name}",
                    )
                )

    if not commands:
        return {"executions": [], "infrastructure_errors": []}

    executions: list[dict[str, Any]] = []
    infrastructure_errors: list[str] = []
    with tempfile.TemporaryDirectory(prefix="qa-sandbox-") as tmp:
        workspace = Path(tmp)
        for file in state["files"]:
            (workspace / file.name).write_text(file.content, encoding="utf-8")
        for command in commands:
            argv = list(command.argv)
            try:
                result = await agent.sandbox.run(
                    SandboxSpec(command=argv, workspace=workspace)
                )
            except SandboxError as exc:
                logger.warning(
                    "qa sandbox infrastructure failure",
                    extra=log_extra(
                        agent=agent.name,
                        command=" ".join(argv),
                        error=f"{type(exc).__name__}: {exc}",
                    ),
                )
                infrastructure_errors.append(
                    f"{' '.join(argv)}: {type(exc).__name__}: {exc}"
                )
                continue
            executions.append(
                {
                    "argv": argv,
                    "purpose": command.purpose,
                    "exit_code": result.exit_code,
                    "timed_out": result.timed_out,
                    "duration_ms": result.duration_ms,
                    "stdout": result.stdout,
                    "stderr": result.stderr,
                }
            )
    logger.info(
        "qa node complete",
        extra=log_extra(
            agent=agent.name,
            node="execute",
            commands=len(executions),
            infrastructure_errors=len(infrastructure_errors),
        ),
    )
    return {
        "executions": executions,
        "infrastructure_errors": infrastructure_errors,
    }


async def report_node(state: QaState, agent: BaseAgent) -> StateUpdate:
    """Narrative frame + system-derived counts, coverage and verdict."""
    executions = state.get("executions", [])
    infrastructure_errors = state.get("infrastructure_errors", [])
    criteria = state.get("criteria", [])
    narrative = await agent.complete_structured(
        node="report",
        system=prompts.SYSTEM_PROMPT,
        user=prompts.report_prompt(
            state["instruction"],
            _json(criteria),
            _json([_for_prompt(execution) for execution in executions]),
            _json(state.get("claimed_evidence", [])),
        ),
        schema=QaNarrative,
        max_tokens=NODE_MAX_TOKENS["report"],
    )
    # Counts, coverage and the verdict are authoritative here, not model output.
    coverage = align_coverage(
        criteria, narrative.criteria_coverage, executed=bool(executions)
    )
    counts = summarize_tests(executions)
    verdict = derive_verdict(
        executions=executions,
        infrastructure_errors=infrastructure_errors,
        coverage=coverage,
    )
    plan = state.get("plan")
    report = {
        "engineer": agent.name,
        "verdict": verdict,
        "title": narrative.title,
        "summary": narrative.summary,
        "criteria": coverage,
        "test_files": list(plan.test_files) if plan is not None else [],
        "commands": executions,
        "commands_executed": len(executions),
        "planned_commands": len(plan.commands) if plan is not None else 0,
        **counts,
        "infrastructure_errors": infrastructure_errors,
        "rejected_commands": state.get("rejected_commands", []),
        "unknown_test_files": state.get("unknown_test_files", []),
        "claimed_evidence": state.get("claimed_evidence", []),
        "recommendations": narrative.recommendations,
        "residual_risks": narrative.residual_risks,
        "limitations": list(QA_LIMITATIONS),
    }
    logger.info(
        "qa node complete",
        extra=log_extra(
            agent=agent.name,
            node="report",
            verdict=verdict,
            tests_executed=counts["tests_executed"],
            tests_failed=counts["tests_failed"],
        ),
    )
    return {"report": report}


def _for_prompt(execution: dict[str, Any]) -> dict[str, Any]:
    """Prompt-sized view of one execution (full output stays in the artifact)."""
    return {
        **execution,
        "stdout": _clip(execution.get("stdout") or ""),
        "stderr": _clip(execution.get("stderr") or ""),
    }


def _clip(text: str) -> str:
    if len(text) <= PROMPT_OUTPUT_CHARS:
        return text
    return f"{text[:PROMPT_OUTPUT_CHARS]}\n... [truncated for the prompt]"


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=lambda o: o.model_dump())


def build_qa_graph(
    agent: BaseAgent,
    *,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
) -> CompiledStateGraph[QaState, None, QaState, QaState]:
    """Compile the graph with the given agent bound into every node."""
    graph = StateGraph(QaState)
    graph.add_node("plan", partial(plan_node, agent=agent))
    graph.add_node("execute", partial(execute_node, agent=agent))
    graph.add_node("report", partial(report_node, agent=agent))
    graph.set_entry_point("plan")
    graph.add_edge("plan", "execute")
    graph.add_edge("execute", "report")
    graph.add_edge("report", END)
    return graph.compile(checkpointer=checkpointer)
