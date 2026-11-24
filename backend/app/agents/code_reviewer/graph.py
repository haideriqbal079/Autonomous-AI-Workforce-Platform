"""LangGraph definition of the Code Reviewer.

Two nodes, two LLM calls, zero executions:

    analyze → report

``analyze`` produces findings only (grounded in the supplied files).
``report`` writes the narrative frame; the **verdict, counts and reviewed-file
list are assembled in code** from the findings and the inputs, so the artifact
cannot claim "approved" over a blocking finding, and cannot claim coverage of a
file it never received (same anti-fabrication pattern as the Research Analyst's
sources and the Software Engineer's execution evidence).

The reviewer never executes code and never edits it: it reads the artifact
payloads handed over by the dispatcher and returns actionable findings.
"""

from __future__ import annotations

import json
import logging
from functools import partial
from typing import Any, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agents.code_reviewer import prompts
from app.agents.code_reviewer.schemas import (
    MAX_FINDINGS,
    CodeUnderReview,
    ReviewAnalysis,
    ReviewFinding,
    ReviewNarrative,
    finding_counts,
    verdict_for,
)
from app.agents.shared.base import BaseAgent
from app.core.logging import log_extra

logger = logging.getLogger(__name__)

NODE_MAX_TOKENS = {
    "analyze": 6000,
    "report": 3000,
}

REVIEW_LIMITATIONS = (
    "Review is static: the reviewer inspected the code as text and did not "
    "execute it (execution is the Software Engineer's sandbox evidence).",
    "Only the supplied files were examined; no linters, type checkers or test "
    "runners were involved, and unchanged parts of the repository were not in "
    "scope.",
)


class ReviewState(TypedDict, total=False):
    """Graph state: validated Pydantic objects between nodes."""

    instruction: str
    supplied_context: str
    files: list[CodeUnderReview]
    evidence: list[dict[str, Any]]
    # Findings the system contributes before the model speaks (e.g. files whose
    # content could not be inlined for review).
    seed_findings: list[ReviewFinding]
    analysis: ReviewAnalysis
    unverified_citations: list[dict[str, Any]]
    report: dict[str, Any]


StateUpdate = ReviewState  # total=False: any subset is a valid partial update


async def analyze_node(state: ReviewState, agent: BaseAgent) -> StateUpdate:
    """Inspect the submission and report grounded findings."""
    known = {file.name for file in state["files"]}
    analysis = await agent.complete_structured(
        node="analyze",
        system=prompts.SYSTEM_PROMPT,
        user=prompts.analyze_prompt(
            state["instruction"],
            _json(
                {
                    "files": [file.model_dump() for file in state["files"]],
                    "execution_evidence": state.get("evidence", []),
                }
            ),
            state.get("supplied_context", ""),
        ),
        schema=ReviewAnalysis,
        max_tokens=NODE_MAX_TOKENS["analyze"],
    )
    # Anti-fabrication: a finding may only cite a file the reviewer was given.
    # Unverifiable citations are recorded (not silently trusted) and dropped.
    kept = [
        finding
        for finding in analysis.findings
        if finding.file is None or finding.file in known
    ]
    unverified = [
        finding.model_dump()
        for finding in analysis.findings
        if finding.file is not None and finding.file not in known
    ]
    if unverified:
        logger.warning(
            "reviewer cited files it was not given; findings dropped",
            extra=log_extra(agent=agent.name, node="analyze", dropped=len(unverified)),
        )
    analysis = analysis.model_copy(update={"findings": kept})
    logger.info(
        "review node complete",
        extra=log_extra(
            agent=agent.name,
            node="analyze",
            files=len(state["files"]),
            findings=len(kept),
            dropped=len(unverified),
        ),
    )
    return {"analysis": analysis, "unverified_citations": unverified}


async def report_node(state: ReviewState, agent: BaseAgent) -> StateUpdate:
    """Narrative frame + the system-derived verdict, counts and coverage."""
    findings = [
        *state.get("seed_findings", []),
        *state["analysis"].findings,
    ][:MAX_FINDINGS]
    reviewed_files = [file.name for file in state["files"]]
    narrative = await agent.complete_structured(
        node="report",
        system=prompts.SYSTEM_PROMPT,
        user=prompts.report_prompt(
            state["instruction"],
            _json([finding.model_dump() for finding in findings]),
            _json(reviewed_files),
        ),
        schema=ReviewNarrative,
        max_tokens=NODE_MAX_TOKENS["report"],
    )
    # Verdict, counts and coverage are authoritative here, not model output.
    report = {
        "reviewer": agent.name,
        "verdict": verdict_for(findings),
        "title": narrative.title,
        "summary": narrative.summary,
        "counts": finding_counts(findings),
        "findings": [finding.model_dump() for finding in findings],
        "reviewed_files": reviewed_files,
        "unreviewed_files": [finding.file for finding in state.get("seed_findings", [])],
        "unverified_citations": state.get("unverified_citations", []),
        "analysis_notes": list(state["analysis"].notes),
        "execution_evidence": state.get("evidence", []),
        "residual_risks": narrative.residual_risks,
        "limitations": list(REVIEW_LIMITATIONS),
    }
    logger.info(
        "review node complete",
        extra=log_extra(
            agent=agent.name,
            node="report",
            verdict=report["verdict"],
            findings=len(findings),
        ),
    )
    return {"report": report}


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=lambda o: o.model_dump())


def build_review_graph(
    agent: BaseAgent,
    *,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
) -> CompiledStateGraph[ReviewState, None, ReviewState, ReviewState]:
    """Compile the graph with the given agent bound into every node."""
    graph = StateGraph(ReviewState)
    graph.add_node("analyze", partial(analyze_node, agent=agent))
    graph.add_node("report", partial(report_node, agent=agent))
    graph.set_entry_point("analyze")
    graph.add_edge("analyze", "report")
    graph.add_edge("report", END)
    return graph.compile(checkpointer=checkpointer)
