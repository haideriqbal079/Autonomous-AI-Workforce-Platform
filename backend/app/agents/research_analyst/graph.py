"""LangGraph definition of the Research Analyst.

Five nodes, one LLM call each, all structured (JSON-mode + Pydantic validation):

    understand -> plan -> analyze -> synthesize -> report

Node 5 (``report``) is deliberately hybrid: the LLM writes only the narrative
frame (title/summary/methodology/limitations) while findings and sources are
assembled in code from earlier validated state â€” the model never gets the
chance to invent a source list.
"""

from __future__ import annotations

import json
import logging
from functools import partial
from typing import Any, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agents.research_analyst import prompts
from app.agents.research_analyst.schemas import (
    Analysis,
    AnalyzeOutput,
    Finding,
    ReportDraft,
    ResearchPlan,
    ResearchReport,
    SuppliedSource,
    Understanding,
)
from app.agents.shared.base import BaseAgent
from app.agents.shared.tools import get_tool_registry
from app.core.logging import log_extra

logger = logging.getLogger(__name__)

# Per-node completion token budgets. gpt-oss spends part of the budget on
# reasoning, so these are generous by design.
NODE_MAX_TOKENS = {
    "understand": 3500,
    "plan": 3000,
    "analyze": 6000,
    "synthesize": 3000,
    "report": 3000,
}

TOOL_LIMITATION = (
    "No external research tools (web search/fetch) were connected to this run: "
    "findings derive from the supplied context and model reasoning only and "
    "were NOT verified against live external sources."
)


class ResearchState(TypedDict, total=False):
    """Graph state: validated Pydantic objects between nodes."""

    question: str
    supplied_context: str
    understanding: Understanding
    plan: ResearchPlan
    findings: list[Finding]
    analysis: Analysis
    report: ResearchReport


StateUpdate = ResearchState  # total=False: any subset of keys is a valid partial update


async def understand_node(state: ResearchState, agent: BaseAgent) -> StateUpdate:
    understanding = await agent.complete_structured(
        node="understand",
        system=prompts.SYSTEM_PROMPT,
        user=prompts.understand_prompt(state["question"], state["supplied_context"]),
        schema=Understanding,
        max_tokens=NODE_MAX_TOKENS["understand"],
    )
    logger.info(
        "research node complete",
        extra=log_extra(
            agent=agent.name, node="understand", key_questions=len(understanding.key_questions)
        ),
    )
    return {"understanding": understanding}


async def plan_node(state: ResearchState, agent: BaseAgent) -> StateUpdate:
    plan = await agent.complete_structured(
        node="plan",
        system=prompts.SYSTEM_PROMPT,
        user=prompts.plan_prompt(
            state["question"],
            json.dumps(state["understanding"].model_dump(), ensure_ascii=False),
        ),
        schema=ResearchPlan,
        max_tokens=NODE_MAX_TOKENS["plan"],
    )
    logger.info(
        "research node complete",
        extra=log_extra(agent=agent.name, node="plan", steps=len(plan.steps)),
    )
    return {"plan": plan}


async def analyze_node(state: ResearchState, agent: BaseAgent) -> StateUpdate:
    result = await agent.complete_structured(
        node="analyze",
        system=prompts.SYSTEM_PROMPT,
        user=prompts.analyze_prompt(
            state["question"],
            json.dumps(state["understanding"].model_dump(), ensure_ascii=False),
            json.dumps(state["plan"].model_dump(), ensure_ascii=False),
            state["supplied_context"],
        ),
        schema=AnalyzeOutput,
        max_tokens=NODE_MAX_TOKENS["analyze"],
    )
    logger.info(
        "research node complete",
        extra=log_extra(agent=agent.name, node="analyze", findings=len(result.findings)),
    )
    return {"findings": result.findings}


async def synthesize_node(state: ResearchState, agent: BaseAgent) -> StateUpdate:
    synthesis = await agent.complete_structured(
        node="synthesize",
        system=prompts.SYSTEM_PROMPT,
        user=prompts.synthesize_prompt(
            json.dumps([finding.model_dump() for finding in state["findings"]], ensure_ascii=False)
        ),
        schema=Analysis,
        max_tokens=NODE_MAX_TOKENS["synthesize"],
    )
    logger.info(
        "research node complete",
        extra=log_extra(agent=agent.name, node="synthesize", gaps=len(synthesis.gaps)),
    )
    return {"analysis": synthesis}


async def report_node(state: ResearchState, agent: BaseAgent) -> StateUpdate:
    draft = await agent.complete_structured(
        node="report",
        system=prompts.SYSTEM_PROMPT,
        user=prompts.report_prompt(
            state["question"],
            json.dumps(state["analysis"].model_dump(), ensure_ascii=False),
            json.dumps([finding.model_dump() for finding in state["findings"]], ensure_ascii=False),
        ),
        schema=ReportDraft,
        max_tokens=NODE_MAX_TOKENS["report"],
    )
    analysis = state["analysis"]
    tools_available = bool(get_tool_registry().get_tools(agent.name))
    limitations = list(draft.limitations)
    if not tools_available and TOOL_LIMITATION not in limitations:
        limitations.append(TOOL_LIMITATION)
    # Sources are assembled in code from user-supplied inputs only â€” the LLM
    # output has no say in the source list (anti-fabrication by construction).
    sources = [
        SuppliedSource(label=label, origin="supplied")
        for label in state["understanding"].supplied_inputs
    ]
    report = ResearchReport(
        title=draft.title,
        summary=draft.summary,
        findings=state["findings"],
        synthesis=analysis.synthesis,
        gaps=analysis.gaps,
        limitations=limitations,
        sources=sources,
        methodology_notes=draft.methodology_notes,
    )
    logger.info(
        "research node complete",
        extra=log_extra(
            agent=agent.name, node="report", findings=len(report.findings), sources=len(sources)
        ),
    )
    return {"report": report}


def build_research_graph(
    agent: BaseAgent,
    *,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
) -> CompiledStateGraph[ResearchState, None, ResearchState, ResearchState]:
    """Compile the graph with the given agent bound into every node.

    When a checkpointer is supplied the thread id selects the run's checkpoint
    lineage (the worker uses the workflow id), enabling resume-after-crash.
    """
    graph = StateGraph(ResearchState)
    graph.add_node("understand", partial(understand_node, agent=agent))
    graph.add_node("plan", partial(plan_node, agent=agent))
    graph.add_node("analyze", partial(analyze_node, agent=agent))
    graph.add_node("synthesize", partial(synthesize_node, agent=agent))
    graph.add_node("report", partial(report_node, agent=agent))
    graph.set_entry_point("understand")
    graph.add_edge("understand", "plan")
    graph.add_edge("plan", "analyze")
    graph.add_edge("analyze", "synthesize")
    graph.add_edge("synthesize", "report")
    graph.add_edge("report", END)
    return graph.compile(checkpointer=checkpointer)
