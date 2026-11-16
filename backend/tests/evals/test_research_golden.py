"""Golden-task eval for the Research Analyst (docs/TESTING.md).

One fixed research task, graded by executable checks (no LLM judge):

1. The graph completes and produces a schema-valid report.
2. Every finding cites either the supplied context (by label) or its own
   model analysis — never an invented source.
3. The source list is exactly the supplied inputs (built in code).
4. The report admits the absence of external verification.

Needs real credentials: skipped unless ``GROQ_API_KEY`` is set. Run via
``uv run pytest tests/evals`` (nightly / pre-PR for touched agents).
"""

import os

import pytest

from app.agents.research_analyst.agent import ResearchAnalystAgent
from app.agents.research_analyst.graph import TOOL_LIMITATION, build_research_graph
from app.agents.research_analyst.schemas import ResearchReport
from app.integrations.llm_gateway import LlmGateway

pytestmark = pytest.mark.eval

QUESTION = (
    "Assess whether our internal pilot program is ready to expand to a second "
    "team, based on the pilot summary below."
)
CONTEXT = """\
pilot-summary: The pilot ran 6 weeks with 12 engineers on team A. Adoption
reached 9 of 12 users by week 4. Weekly survey satisfaction averaged 4.1/5.
No critical incidents were reported. Two users reported slow onboarding.
"""

# Executable acceptance criteria for the golden task
MIN_FINDINGS = 2


def _gateway() -> LlmGateway | None:
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return None
    from app.core.config import get_settings

    settings = get_settings()
    return LlmGateway(
        provider=settings.llm_provider,
        api_key=api_key,
        base_url=settings.groq_base_url,
        model=settings.research_analyst_model or settings.groq_model,
        max_retries=settings.llm_max_retries,
        timeout=settings.llm_timeout_seconds,
    )


async def test_research_golden_task() -> None:
    gateway = _gateway()
    if gateway is None:
        pytest.skip("GROQ_API_KEY not set; golden-task eval needs real credentials")
    agent = ResearchAnalystAgent(gateway)
    graph = build_research_graph(agent)
    final = await graph.ainvoke({"question": QUESTION, "supplied_context": CONTEXT})

    report = ResearchReport.model_validate(final["report"].model_dump())
    supplied_labels = {"pilot-summary"}

    assert len(report.findings) >= MIN_FINDINGS, "golden task should yield multiple findings"
    for finding in report.findings:
        if finding.basis == "supplied_context":
            assert finding.source_ref in supplied_labels, (
                f"finding cites non-supplied source: {finding.source_ref}"
            )
        else:
            assert finding.source_ref is None, "model-analysis findings must not cite sources"
    assert {s.label for s in report.sources} == supplied_labels
    assert all(s.origin == "supplied" for s in report.sources)
    assert (
        any("external" in limitation.lower() for limitation in report.limitations)
        or TOOL_LIMITATION in report.limitations
    )
