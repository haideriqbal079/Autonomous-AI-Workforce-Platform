"""Data Analyst agent unit tests: no LLM, no real Docker.

The graph runs against the canned ``FakeCodeGateway`` and an in-memory sandbox
double that writes the files a real program would. These tests pin the honesty
contract: uploaded data is copied into the exact workspace the sandbox mounts,
the report is built from what the program actually wrote, and a failing run is
reported as a failure rather than invented away.
"""

from __future__ import annotations

import base64
import json
import uuid
from pathlib import Path
from typing import Any

import pytest

from app.agents.data_analyst.agent import DataAnalystAgent
from app.agents.data_analyst.graph import (
    DATA_LIMITATIONS,
    DataState,
    build_data_graph,
)
from app.agents.data_analyst.schemas import (
    RESULT_FILE,
    AnalysisPlan,
    AnalysisSubmission,
)
from app.agents.orchestrator.scheduler import TaskView
from app.agents.shared.tasks import TaskContext
from app.core.config import get_settings
from app.integrations.sandbox import SandboxResult, SandboxSpec, SandboxUnavailableError
from tests.fakes import (
    FakeCodeGateway,
    FakeSandboxClient,
    data_analyst_responses,
)

pytestmark = pytest.mark.unit

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"fake-png-body"
RESULT_PAYLOAD = {
    "headline": "North leads revenue",
    "metrics": {"north": 30.0, "south": 10.0},
    "tables": [{"title": "By region", "columns": ["region", "revenue"], "rows": [["north", 30]]}],
    "notes": ["Synthetic fixture."],
}


class WritingSandbox(FakeSandboxClient):
    """Sandbox double that simulates the program writing its output files."""

    def __init__(
        self,
        *,
        result: dict[str, Any] | None = None,
        write_result: bool = True,
        write_chart: bool = True,
        exit_code: int = 0,
        stderr: str = "",
    ) -> None:
        super().__init__(
            SandboxResult(
                exit_code=exit_code,
                stdout="north    30\nsouth    10\n",
                stderr=stderr,
                timed_out=False,
                duration_ms=25,
            )
        )
        self.result = RESULT_PAYLOAD if result is None else result
        self.write_result = write_result
        self.write_chart = write_chart
        self.workspace_during_run: Path | None = None

    async def run(self, spec: SandboxSpec) -> SandboxResult:
        self.specs.append(spec)
        self.workspace_snapshots.append(self._snapshot(spec.workspace))
        assert spec.workspace is not None
        self.workspace_during_run = spec.workspace
        if self.write_result:
            (spec.workspace / RESULT_FILE).write_text(
                json.dumps(self.result), encoding="utf-8"
            )
        if self.write_chart:
            (spec.workspace / "chart.png").write_bytes(PNG_BYTES)
        return self._results[0]


def _task() -> TaskView:
    return TaskView(
        id=uuid.uuid4(),
        title="Revenue by region",
        description="Analyse the uploaded sales data.",
        assigned_agent="data_analyst",
    )


def _agent(sandbox: Any | None = None) -> DataAnalystAgent:
    return DataAnalystAgent(
        FakeCodeGateway(data_analyst_responses()),
        sandbox=sandbox if sandbox is not None else WritingSandbox(),
    )


def _initial(dataset_path: Path | None = None) -> DataState:
    state: DataState = {
        "instruction": "Which region has the most revenue?",
        "supplied_context": "",
    }
    if dataset_path is not None:
        state["datasets"] = [
            {
                "id": str(uuid.uuid4()),
                "name": dataset_path.name,
                "path": str(dataset_path),
            }
        ]
    return state


@pytest.fixture
def dataset(tmp_path: Path) -> Path:
    path = tmp_path / "sales.csv"
    path.write_text("region,revenue\nnorth,30\nsouth,10\n", encoding="utf-8")
    return path


class TestSchemas:
    def test_plan_entrypoint_must_be_a_planned_file(self) -> None:
        with pytest.raises(ValueError, match="entrypoint"):
            AnalysisPlan(
                approach="a",
                files=[{"path": "analysis.py", "purpose": "p"}],
                entrypoint="other.py",
            )

    def test_submission_entrypoint_must_be_submitted(self) -> None:
        with pytest.raises(ValueError, match="entrypoint"):
            AnalysisSubmission(
                files=[{"path": "analysis.py", "content": "print(1)"}],
                entrypoint="other.py",
            )

    def test_chart_must_be_png(self) -> None:
        with pytest.raises(ValueError, match="\\.png"):
            AnalysisPlan(
                approach="a",
                files=[{"path": "analysis.py", "purpose": "p"}],
                entrypoint="analysis.py",
                charts=[{"filename": "chart.jpg", "title": "T", "kind": "bar"}],
            )

    def test_charts_cannot_collide_with_code_files(self) -> None:
        with pytest.raises(ValueError, match="collide"):
            AnalysisPlan(
                approach="a",
                files=[{"path": "chart.png", "purpose": "p"}],
                entrypoint="chart.png",
                charts=[{"filename": "chart.png", "title": "T", "kind": "bar"}],
            )

    def test_rejects_directory_paths(self) -> None:
        with pytest.raises(ValueError, match="plain file name"):
            AnalysisSubmission(
                files=[{"path": "pkg/analysis.py", "content": "print(1)"}],
                entrypoint="pkg/analysis.py",
            )


class TestGraph:
    async def test_happy_path_copies_dataset_and_reports_real_output(
        self, dataset: Path
    ) -> None:
        settings = get_settings()
        sandbox = WritingSandbox()
        agent = _agent(sandbox)

        final = await build_data_graph(agent).ainvoke(_initial(dataset))

        # Exactly one sandbox execution, running the planned entrypoint.
        assert len(sandbox.specs) == 1
        spec = sandbox.specs[0]
        assert spec.command == ["python", "analysis.py"]
        assert spec.image == settings.sandbox_data_image
        assert spec.memory_mb == settings.sandbox_data_memory_mb
        assert spec.timeout_seconds == settings.sandbox_data_timeout_seconds
        assert spec.env["MPLBACKEND"] == "Agg"
        assert spec.env["MPLCONFIGDIR"] == "/tmp/mpl"

        # The generated file AND the uploaded dataset are at the mount point.
        snapshot = sandbox.workspace_snapshots[0]
        assert snapshot is not None
        assert "analysis.py" in snapshot
        assert snapshot["sales.csv"] == dataset.read_text(  # noqa: ASYNC240 — test I/O
            encoding="utf-8"
        )

        # Inspection is delimited as untrusted data and shows the CSV header.
        inspection = final["inspection"]
        assert 'source="data-inspection"' in inspection
        assert "UNTRUSTED DATA" in inspection
        assert "region" in inspection and "revenue" in inspection

        # Evidence is assembled in code from the real run.
        report = final["report"]
        assert final["result"] == RESULT_PAYLOAD
        assert report["result"] == RESULT_PAYLOAD
        assert report["execution"]["exit_code"] == 0
        assert report["execution"]["command"] == ["python", "analysis.py"]
        assert report["execution"]["datasets"] == ["sales.csv"]
        assert report["entrypoint"] == "analysis.py"
        assert report["files"] == [
            {"path": "analysis.py", "purpose": "Computes revenue by region"}
        ]
        assert report["charts"] == [
            {"name": "chart.png", "title": "Revenue by region", "kind": "bar"}
        ]
        assert report["datasets"][0]["name"] == "sales.csv"
        assert final["charts"][0]["data_base64"] == base64.b64encode(PNG_BYTES).decode(
            "ascii"
        )
        assert all(note in report["limitations"] for note in DATA_LIMITATIONS)

        # The workspace is ephemeral, removed when execution returns.
        assert sandbox.workspace_during_run is not None
        assert not sandbox.workspace_during_run.exists()

    async def test_missing_result_and_chart_are_reported_honestly(
        self, dataset: Path
    ) -> None:
        sandbox = WritingSandbox(write_result=False, write_chart=False)
        final = await build_data_graph(_agent(sandbox)).ainvoke(_initial(dataset))

        assert final["result"] is None
        assert final["charts"] == []
        execution = final["report"]["execution"]
        assert execution["result_present"] is False
        assert "result.json" in execution["result_error"]
        assert execution["chart_errors"] == ["chart.png: not written by the program"]
        assert final["report"]["result"] is None

    async def test_failing_program_is_a_result_not_an_exception(
        self, dataset: Path
    ) -> None:
        sandbox = WritingSandbox(
            write_result=False, write_chart=False, exit_code=1, stderr="Traceback: boom"
        )
        final = await build_data_graph(_agent(sandbox)).ainvoke(_initial(dataset))

        execution = final["report"]["execution"]
        assert execution["exit_code"] == 1
        assert "boom" in execution["stderr"]
        assert final["report"]["result"] is None

    async def test_sandbox_infrastructure_failure_propagates(self, dataset: Path) -> None:
        class Unavailable:
            async def run(self, spec: SandboxSpec) -> SandboxResult:
                raise SandboxUnavailableError("docker down")

        agent = DataAnalystAgent(
            FakeCodeGateway(data_analyst_responses()), sandbox=Unavailable()
        )
        with pytest.raises(SandboxUnavailableError):
            await build_data_graph(agent).ainvoke(_initial(dataset))


class TestExecuteTask:
    async def test_outcome_carries_code_chart_result_and_report(
        self, dataset: Path
    ) -> None:
        outcome = await _agent(WritingSandbox()).execute_task(
            _task(),
            TaskContext(
                instruction="Which region has the most revenue?",
                datasets=[
                    {
                        "id": str(uuid.uuid4()),
                        "name": dataset.name,
                        "path": str(dataset),
                    }
                ],
            ),
        )
        drafts = {draft.name: draft for draft in outcome.artifacts}
        assert list(drafts) == ["analysis.py", "chart.png", RESULT_FILE, "report.json"]
        assert drafts["analysis.py"].kind == "code_file"
        assert drafts["chart.png"].kind == "data"
        assert drafts["chart.png"].content["mime_type"] == "image/png"
        assert drafts["chart.png"].content["data_base64"] == base64.b64encode(
            PNG_BYTES
        ).decode("ascii")
        assert drafts[RESULT_FILE].content == RESULT_PAYLOAD
        assert drafts["report.json"].content["result"] == RESULT_PAYLOAD
        assert outcome.summary == "North leads revenue in the uploaded sales dataset."

    async def test_result_artifact_carries_the_failure_reason(self) -> None:
        outcome = await _agent(
            WritingSandbox(write_result=False, write_chart=False)
        ).execute_task(_task(), TaskContext())
        result = next(draft for draft in outcome.artifacts if draft.name == RESULT_FILE)
        assert result.content == {"error": "the program did not write result.json"}

    async def test_instruction_falls_back_to_task_title(self) -> None:
        outcome = await _agent().execute_task(_task(), TaskContext())
        assert outcome.artifacts


class TestRebuildContract:
    async def test_with_tracking_preserves_the_injected_sandbox(self) -> None:
        from app.agents.shared.tracking import TrackingGateway
        from tests.fakes import FakeLlmCallSink, FakeResearchGateway, research_responses

        sandbox = WritingSandbox()
        agent = DataAnalystAgent(
            FakeCodeGateway(data_analyst_responses()),
            model="custom-data-model",
            temperature=0.4,
            sandbox=sandbox,
        )
        tracking = TrackingGateway(
            FakeResearchGateway(research_responses()), FakeLlmCallSink()
        )
        rebuilt = agent.with_tracking(tracking)
        assert type(rebuilt) is DataAnalystAgent
        assert rebuilt.gateway is tracking
        assert rebuilt.model == "custom-data-model"
        assert rebuilt.temperature == 0.4
        # A rebuild that fell back to the process-wide client would hit Docker.
        assert rebuilt.sandbox is sandbox
