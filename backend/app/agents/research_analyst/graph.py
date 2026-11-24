"""LangGraph definition of the Research Analyst.

Six nodes: five LLM calls (JSON-mode + Pydantic validation) plus one tool node:

    understand -> plan -> search -> analyze -> synthesize -> report

``search`` consults the allowlisted ``web-search`` tool when configured (the
registry, not the prompt, decides availability); its output is delimited as
untrusted data. ``report`` is deliberately hybrid: the LLM writes only the
narrative frame (title/summary/methodology/limitations) while findings and
sources are assembled in code from earlier validated state — the model never
gets the chance to invent a source list.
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
from app.agents.shared.tools import get_tool_registry, wrap_tool_observation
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

WEB_LIMITATION = (
    "Web-search observations were consulted as untrusted data and may be "
    "incomplete or wrong; individual findings are not attributed to specific "
    "web sources."
)


class ResearchState(TypedDict, total=False):
    """Graph state: validated Pydantic objects between nodes."""

    question: str
    supplied_context: str
    understanding: Understanding
    plan: ResearchPlan
    search_observations: str
    web_sources: list[SuppliedSource]
    findings: list[Finding]
    analysis: Analysis
    report: ResearchReport


StateUpdate = ResearchState  # total=False: any subset of keys is a valid partial update


def _search_tools(agent: BaseAgent) -> list[Any]:
    """The research tool the graph can actually use (registry-mediated)."""
    return [
        tool for tool in get_tool_registry().get_tools(agent.name) if tool.name == "search"
    ]


async def understand_node(state: ResearchState, agent: BaseAgent) -> StateUpdate:
    understanding = await agent.complete_structured(
        node="understand",
        system=prompts.SYSTEM_PROMPT,
        user=prompts.understand_prompt(
            state["question"],
            state["supplied_context"],
            tools_available=bool(_search_tools(agent)),
        ),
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
            tools_available=bool(_search_tools(agent)),
        ),
        schema=ResearchPlan,
        max_tokens=NODE_MAX_TOKENS["plan"],
    )
    logger.info(
        "research node complete",
        extra=log_extra(agent=agent.name, node="plan", steps=len(plan.steps)),
    )
    return {"plan": plan}


async def search_node(state: ResearchState, agent: BaseAgent) -> StateUpdate:
    """Enrich the analysis with allowlisted web-search observations.

    No LLM call: the tool output is untrusted data and is delimited as such. A
    tool/network failure degrades to "no observations" (and the report says so)
    rather than failing the research task.
    """
    tools = _search_tools(agent)
    if not tools:
        return {"search_observations": "", "web_sources": []}
    tool = tools[0]
    blocks: list[str] = []
    sources: list[SuppliedSource] = []
    seen: set[str] = set()
    for query in state["plan"].planned_queries[:2]:
        try:
            result = await tool({"query": query, "limit": 3})
        except Exception as exc:  # noqa: BLE001  # tool failures never fail research
            logger.warning(
                "research search tool failed",
                extra=log_extra(agent=agent.name, error=str(exc)),
            )
            continue
        if not result.ok:
            continue
        try:
            payload = json.loads(result.content)
        except (json.JSONDecodeError, TypeError):
            continue
        rows = payload.get("results", []) if isinstance(payload, dict) else []
        for row in rows[:3] if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            url = str(row.get("url", "")).strip()
            if not url or url in seen:
                continue
            seen.add(url)
            title = str(row.get("title", "")).strip() or url
            snippet = str(row.get("snippet", "")).strip()
            sources.append(SuppliedSource(label=title, origin="web", url=url))
            blocks.append(f"- {title} ({url}): {snippet}")
    observations = (
        wrap_tool_observation("\n".join(blocks), source="web-search") if blocks else ""
    )
    logger.info(
        "research node complete",
        extra=log_extra(
            agent=agent.name,
            node="search",
            sources=len(sources),
            queries=len(state["plan"].planned_queries[:2]),
        ),
    )
    return {"search_observations": observations, "web_sources": sources}


async def analyze_node(state: ResearchState, agent: BaseAgent) -> StateUpdate:
    observations = state.get("search_observations", "")
    result = await agent.complete_structured(
        node="analyze",
        system=prompts.SYSTEM_PROMPT,
        user=prompts.analyze_prompt(
            state["question"],
            json.dumps(state["understanding"].model_dump(), ensure_ascii=False),
            json.dumps(state["plan"].model_dump(), ensure_ascii=False),
            state["supplied_context"],
            tool_observations=observations,
            tools_available=bool(observations),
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
            tools_available=bool(state.get("web_sources")),
        ),
        schema=ReportDraft,
        max_tokens=NODE_MAX_TOKENS["report"],
    )
    analysis = state["analysis"]
    web_sources = list(state.get("web_sources", []))
    limitations = list(draft.limitations)
    limitation = WEB_LIMITATION if web_sources else TOOL_LIMITATION
    if limitation not in limitations:
        limitations.append(limitation)
    # Sources are assembled in code from user-supplied inputs only â€” the LLM
    # output has no say in the source list (anti-fabrication by construction).
    sources = [
        SuppliedSource(label=label, origin="supplied")
        for label in state["understanding"].supplied_inputs
    ] + web_sources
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
    graph.add_node("search", partial(search_node, agent=agent))
    graph.add_node("analyze", partial(analyze_node, agent=agent))
    graph.add_node("synthesize", partial(synthesize_node, agent=agent))
    graph.add_node("report", partial(report_node, agent=agent))
    graph.set_entry_point("understand")
    graph.add_edge("understand", "plan")
    graph.add_edge("plan", "search")
    graph.add_edge("search", "analyze")
    graph.add_edge("analyze", "synthesize")
    graph.add_edge("synthesize", "report")
    graph.add_edge("report", END)
    return graph.compile(checkpointer=checkpointer)
