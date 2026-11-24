"""LangGraph definition of the Software Engineer.

Four nodes, three LLM calls, one sandbox execution (no LLM):

    plan -> code -> execute -> report

``execute`` never touches the host: generated files are written to a fresh
per-attempt workspace and run via ``SandboxClient.run`` inside the hardened
container (docs/ARCHITECTURE.md §6). ``report`` is hybrid like the Research
Analyst's: the LLM writes only the narrative frame while the execution
evidence (exit code, captured output, timeout flag) is attached in code from
the actual ``SandboxResult`` — the model cannot fabricate a successful run.
"""

from __future__ import annotations

import logging
import tempfile
from functools import partial
from pathlib import Path
from typing import Any, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agents.shared.base import BaseAgent
from app.agents.software_engineer import prompts
from app.agents.software_engineer.schemas import (
    CodePlan,
    CodeReport,
    CodeSubmission,
)
from app.core.logging import log_extra
from app.integrations.sandbox import SandboxSpec

logger = logging.getLogger(__name__)

NODE_MAX_TOKENS = {
    "plan": 3000,
    "code": 8000,
    "report": 3000,
}

SANDBOX_NOTE = (
    "Generated code was executed ONLY in an isolated Docker sandbox (no "
    "network, non-root, read-only rootfs); stdout/stderr are byte-captured "
    "and truncated."
)


class SoftwareState(TypedDict, total=False):
    """Graph state: validated Pydantic objects between nodes."""

    instruction: str
    supplied_context: str
    # Gate-driven revision context (0 / empty for the first implementation and
    # for ordinary failure retries): bounded findings + the latest outputs.
    revision: int
    feedback: list[dict[str, Any]]
    prior_artifacts: list[dict[str, Any]]
    plan: CodePlan
    code: CodeSubmission
    execution: dict[str, Any]
    report: dict[str, Any]


StateUpdate = SoftwareState  # total=False: any subset is a valid partial update


async def plan_node(state: SoftwareState, agent: BaseAgent) -> StateUpdate:
    plan = await agent.complete_structured(
        node="plan",
        system=prompts.SYSTEM_PROMPT,
        user=prompts.plan_prompt(
            state["instruction"],
            state.get("supplied_context", ""),
            revision=state.get("revision", 0),
            feedback=state.get("feedback", []),
            prior_artifacts=state.get("prior_artifacts", []),
        ),
        schema=CodePlan,
        max_tokens=NODE_MAX_TOKENS["plan"],
    )
    logger.info(
        "software node complete",
        extra=log_extra(
            agent=agent.name,
            node="plan",
            files=len(plan.files),
            revision=state.get("revision", 0),
        ),
    )
    return {"plan": plan}


async def code_node(state: SoftwareState, agent: BaseAgent) -> StateUpdate:
    code = await agent.complete_structured(
        node="code",
        system=prompts.SYSTEM_PROMPT,
        user=prompts.code_prompt(
            _json(state["plan"]),
            revision=state.get("revision", 0),
            feedback=state.get("feedback", []),
            prior_artifacts=state.get("prior_artifacts", []),
        ),
        schema=CodeSubmission,
        max_tokens=NODE_MAX_TOKENS["code"],
    )
    logger.info(
        "software node complete",
        extra=log_extra(agent=agent.name, node="code", files=len(code.files)),
    )
    return {"code": code}


async def execute_node(state: SoftwareState, agent: Any) -> StateUpdate:
    """Run the submission in the sandbox (never the host) and capture evidence.

    Any infrastructure failure (Docker down, image missing) raises — the
    attempt fails and the orchestrator's retry policy applies. A *failing
    program* (non-zero exit, timeout) is NOT a task failure: the run
    completes and the report states the outcome honestly (the review gates
    that judge quality land in a later milestone).
    """
    from app.agents.software_engineer.agent import SoftwareEngineerAgent

    assert isinstance(agent, SoftwareEngineerAgent)
    submission = state["code"]
    with tempfile.TemporaryDirectory(prefix="se-sandbox-") as tmp:
        workspace = Path(tmp)
        for file in submission.files:
            (workspace / file.path).write_text(file.content, encoding="utf-8")
        result = await agent.sandbox.run(
            SandboxSpec(command=["python", submission.entrypoint], workspace=workspace)
        )
    execution = {
        "command": ["python", submission.entrypoint],
        "exit_code": result.exit_code,
        "timed_out": result.timed_out,
        "duration_ms": result.duration_ms,
        "stdout": result.stdout,
        "stderr": result.stderr,
    }
    logger.info(
        "software node complete",
        extra=log_extra(
            agent=agent.name,
            node="execute",
            exit_code=result.exit_code,
            timed_out=result.timed_out,
            duration_ms=result.duration_ms,
        ),
    )
    return {"execution": execution}


async def report_node(state: SoftwareState, agent: BaseAgent) -> StateUpdate:
    draft = await agent.complete_structured(
        node="report",
        system=prompts.SYSTEM_PROMPT,
        user=prompts.report_prompt(
            state["instruction"],
            _json(state["plan"]),
            _json(state["execution"]),
        ),
        schema=CodeReport,
        max_tokens=NODE_MAX_TOKENS["report"],
    )
    plan = state["plan"]
    limitations = list(draft.limitations)
    if SANDBOX_NOTE not in limitations:
        limitations.append(SANDBOX_NOTE)
    # Execution evidence is assembled in code from the real SandboxResult —
    # the LLM output has no say in it (anti-fabrication by construction).
    report = {
        "title": draft.title,
        "summary": draft.summary,
        "methodology_notes": draft.methodology_notes,
        "limitations": limitations,
        "approach": plan.approach,
        "entrypoint": state["code"].entrypoint,
        "revision": state.get("revision", 0),
        "files": [
            {"path": spec.path, "purpose": spec.purpose} for spec in plan.files
        ],
        "execution": state["execution"],
    }
    logger.info(
        "software node complete",
        extra=log_extra(
            agent=agent.name,
            node="report",
            exit_code=state["execution"].get("exit_code"),
        ),
    )
    return {"report": report}


def _json(value: Any) -> str:
    import json

    return json.dumps(value, ensure_ascii=False, default=lambda o: o.model_dump())


def build_software_graph(
    agent: BaseAgent,
    *,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
) -> CompiledStateGraph[SoftwareState, None, SoftwareState, SoftwareState]:
    """Compile the graph with the given agent bound into every node."""
    graph = StateGraph(SoftwareState)
    graph.add_node("plan", partial(plan_node, agent=agent))
    graph.add_node("code", partial(code_node, agent=agent))
    graph.add_node("execute", partial(execute_node, agent=agent))
    graph.add_node("report", partial(report_node, agent=agent))
    graph.set_entry_point("plan")
    graph.add_edge("plan", "code")
    graph.add_edge("code", "execute")
    graph.add_edge("execute", "report")
    graph.add_edge("report", END)
    return graph.compile(checkpointer=checkpointer)
