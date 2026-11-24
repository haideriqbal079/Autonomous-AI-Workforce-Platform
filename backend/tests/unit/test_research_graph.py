"""Graph tests for the Research Analyst (no LLM, no DB).

The fake gateway dispatches on each prompt's ``Node: <name>`` marker (a
documented stable contract of ``prompts.py``). These tests pin the graph
behavior: five nodes run in order, the report is assembled in code from
validated state, and the source list can only ever come from user-supplied
inputs — the LLM has no say in it (anti-fabrication by construction).
"""

import json

import pytest

from app.agents.research_analyst.agent import ResearchAnalystAgent
from app.agents.research_analyst.graph import (
    NODE_MAX_TOKENS,
    TOOL_LIMITATION,
    WEB_LIMITATION,
    build_research_graph,
)
from app.agents.research_analyst.schemas import ResearchReport
from app.agents.shared.tool_registry import (
    ToolAllowlistEntry,
    ToolRegistry,
    configure_tool_registry,
)
from app.integrations.mcp_client import McpCallResult
from tests.fakes import FakeResearchGateway, research_responses

pytestmark = pytest.mark.unit

NODE_ORDER = ["understand", "plan", "analyze", "synthesize", "report"]


@pytest.fixture
def gateway() -> FakeResearchGateway:
    return FakeResearchGateway(research_responses())


@pytest.fixture
def graph(gateway: FakeResearchGateway):  # type: ignore[no-untyped-def]
    return build_research_graph(ResearchAnalystAgent(gateway))


async def test_graph_runs_all_five_nodes_in_order(graph, gateway) -> None:  # type: ignore[no-untyped-def]
    final = await graph.ainvoke(
        {"question": "Assess the pilot program.", "supplied_context": "user-brief: ..."}
    )
    assert gateway.calls == NODE_ORDER
    report: ResearchReport = final["report"]
    assert report.title == "Pilot assessment"
    assert len(report.findings) == 2


async def test_report_sources_come_only_from_supplied_inputs(graph, gateway) -> None:  # type: ignore[no-untyped-def]
    """Even when the model fabricates a 'sources' key, the graph rebuilds the
    source list in code from the understanding node's supplied_inputs."""
    final = await graph.ainvoke({"question": "Assess.", "supplied_context": "brief"})
    report: ResearchReport = final["report"]
    labels = {s.label for s in report.sources}
    assert labels == {"user-brief", "metrics-export"}
    assert all(s.origin == "supplied" for s in report.sources)
    assert "https://fabricated.example.com" not in json.dumps(report.model_dump(mode="json"))


async def test_tool_limitation_added_when_no_tools_connected(graph) -> None:  # type: ignore[no-untyped-def]
    final = await graph.ainvoke({"question": "Assess.", "supplied_context": ""})
    report: ResearchReport = final["report"]
    assert TOOL_LIMITATION in report.limitations


async def test_node_token_budgets_respected(graph, gateway) -> None:  # type: ignore[no-untyped-def]
    await graph.ainvoke({"question": "Assess.", "supplied_context": "brief"})
    for node in NODE_ORDER:
        assert gateway.max_tokens[node] == NODE_MAX_TOKENS[node]


async def test_graph_compiles_without_checkpointer(graph) -> None:  # type: ignore[no-untyped-def]
    """Plain invoke path (sync API endpoint) needs no checkpointer."""
    final = await graph.ainvoke({"question": "Assess.", "supplied_context": "brief"})
    assert final["report"] is not None


class FakeSearchClient:
    async def call_tool(self, name: str, arguments: dict[str, object]) -> McpCallResult:
        assert name == "search"
        return McpCallResult(
            ok=True,
            content=json.dumps(
                {
                    "query": arguments["query"],
                    "results": [
                        {
                            "title": "Pilot program",
                            "snippet": "A real search observation.",
                            "url": "https://example.org/pilot",
                        }
                    ],
                }
            ),
        )


class FakeSearchPool:
    async def client(self, server: str) -> FakeSearchClient:
        assert server == "web-search"
        return FakeSearchClient()


async def test_search_tool_enriches_analysis_and_code_built_sources(
    gateway: FakeResearchGateway,
) -> None:
    registry = ToolRegistry(
        pool=FakeSearchPool(),  # type: ignore[arg-type]
        allowlist=(
            ToolAllowlistEntry(
                server="web-search",
                tool_name="search",
                allowed_agents=frozenset({"research_analyst"}),
                risk_class="auto",
            ),
        ),
    )
    configure_tool_registry(registry)
    try:
        final = await build_research_graph(ResearchAnalystAgent(gateway)).ainvoke(
            {"question": "Assess the pilot.", "supplied_context": "brief"}
        )
    finally:
        configure_tool_registry(ToolRegistry())

    report: ResearchReport = final["report"]
    assert gateway.calls == NODE_ORDER
    analyze_prompt = next(p for p in gateway.prompts if p.rstrip().endswith("Node: analyze"))
    assert '<tool_output source="web-search">' in analyze_prompt
    assert "UNTRUSTED DATA" in analyze_prompt
    assert any(
        source.origin == "web" and source.url == "https://example.org/pilot"
        for source in report.sources
    )
    assert WEB_LIMITATION in report.limitations
    assert TOOL_LIMITATION not in report.limitations
