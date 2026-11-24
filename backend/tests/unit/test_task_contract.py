"""Task-dispatch contract tests (Phase 3 M2): the specialist seam.

Covers the shared contract schemas, the ``BaseAgent`` defaults
(``execute_task`` raises; ``with_tracking`` rebuilds the same agent type),
and the Research Analyst's specialist implementation (behavior parity: one
``report.json`` artifact, summary carried over).
"""

import uuid

import pytest

from app.agents.orchestrator.scheduler import TaskView
from app.agents.research_analyst.agent import ResearchAnalystAgent
from app.agents.shared.base import BaseAgent
from app.agents.shared.tasks import (
    ARTIFACT_KINDS,
    ArtifactDraft,
    TaskContext,
    TaskOutcome,
)
from app.agents.shared.tracking import TrackingGateway
from tests.fakes import FakeLlmCallSink, FakeResearchGateway, research_responses

pytestmark = pytest.mark.unit


def _task() -> TaskView:
    return TaskView(
        id=uuid.uuid4(),
        title="Scan A",
        description="Do the scan.",
        acceptance_criteria=["Fast."],
        attempt=1,
        max_retries=2,
    )


class TestArtifactDraft:
    def test_kind_is_the_documented_enum(self) -> None:
        assert ARTIFACT_KINDS == (
            "code_file",
            "report",
            "qa_report",
            "review",
            "data",
            "other",
        )

    def test_rejects_path_separators(self) -> None:
        for bad in ("../evil.json", "sub/dir.json", "back\\slash.json", ".", ".."):
            with pytest.raises(ValueError, match="plain file name"):
                ArtifactDraft(name=bad, kind="data", content={})

    def test_accepts_plain_name_and_defaults(self) -> None:
        draft = ArtifactDraft(name="report.json", content={"ok": True})
        assert draft.kind == "other"
        assert draft.summary is None


class TestTaskOutcome:
    def test_requires_prompt_safe_summary(self) -> None:
        with pytest.raises(ValueError, match="summary"):
            TaskOutcome(summary="")

    def test_artifacts_default_empty(self) -> None:
        outcome = TaskOutcome(summary="done")
        assert outcome.artifacts == []


class TestBaseAgentDefaults:
    async def test_execute_task_raises_by_default(self) -> None:
        class Bare(BaseAgent):
            name = "bare"

        with pytest.raises(NotImplementedError, match="execute_task"):
            await Bare(FakeResearchGateway(research_responses())).execute_task(
                _task(), TaskContext(instruction="x")
            )

    async def test_with_tracking_rebuilds_same_type(self) -> None:
        gateway = FakeResearchGateway(research_responses())
        agent = ResearchAnalystAgent(gateway, model="custom-model", temperature=0.4)
        tracking = TrackingGateway(gateway, FakeLlmCallSink())
        rebuilt = agent.with_tracking(tracking)
        assert type(rebuilt) is ResearchAnalystAgent
        assert rebuilt.gateway is tracking
        assert rebuilt.model == "custom-model"
        assert rebuilt.temperature == 0.4
        # The original agent is untouched (registry instances are shared).
        assert agent.gateway is gateway


class TestResearchAnalystExecuteTask:
    async def test_produces_one_report_json_artifact(self) -> None:
        agent = ResearchAnalystAgent(FakeResearchGateway(research_responses()))
        outcome = await agent.execute_task(
            _task(), TaskContext(instruction="Scan A. Do the scan.", supplied_context="")
        )
        assert outcome.summary, "summary must feed downstream context"
        assert [draft.name for draft in outcome.artifacts] == ["report.json"]
        draft = outcome.artifacts[0]
        assert draft.kind == "report"
        content = draft.content
        assert content["summary"] == outcome.summary
        assert content["findings"], "validated research payload is preserved"
