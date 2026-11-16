"""Research Analyst agent: LangGraph execution behind the shared agent contract."""

from __future__ import annotations

from app.agents.research_analyst.graph import build_research_graph
from app.agents.research_analyst.schemas import ResearchReport
from app.agents.shared.base import BaseAgent, LlmClientProtocol


class ResearchAnalystAgent(BaseAgent):
    name = "research_analyst"

    async def run(self, question: str, supplied_context: str = "") -> ResearchReport:
        """Run the full research graph and return the validated final report."""
        graph = build_research_graph(self)
        final_state = await graph.ainvoke(
            {"question": question, "supplied_context": supplied_context}
        )
        return ResearchReport.model_validate(final_state["report"])


def build_research_analyst(
    model: str | None = None, gateway: LlmClientProtocol | None = None
) -> ResearchAnalystAgent:
    """Registry builder: receives the per-agent model and the shared gateway.

    ``gateway`` comes from the registry (application lifespan); tests may pass
    a fake directly.
    """
    if gateway is None:
        from app.integrations.llm_gateway import get_llm_gateway

        gateway = get_llm_gateway()
    return ResearchAnalystAgent(gateway, model=model)
