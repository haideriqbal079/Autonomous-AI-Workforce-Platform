"""Golden-task eval for the Data Analyst (docs/TESTING.md).

One fixed analysis task over a tiny uploaded CSV, graded by executable checks
(no LLM judge):

1. The agent plans, generates and runs a program in the **real** data sandbox.
2. Execution exits 0 and the program wrote ``result.json``.
3. The result actually answers the question: total revenue is 60 and the
   leading region is north (case-insensitive), proving the CSV was read.
4. At least one chart artifact is a decodable PNG, and the report's evidence
   matches the real run (exit code, stdout, dataset name) without inventing it.

Needs real credentials, Docker, and the data image built from
``infra/docker/Dockerfile.data-sandbox`` (``docker compose ... build
sandbox-data``). Skipped otherwise. Run via ``uv run pytest tests/evals``.
"""

from __future__ import annotations

import base64
import json
import os
import tempfile
import uuid
from pathlib import Path

import pytest

from app.agents.data_analyst.agent import DataAnalystAgent
from app.agents.data_analyst.graph import DATA_LIMITATIONS
from app.agents.data_analyst.schemas import RESULT_FILE
from app.agents.orchestrator.scheduler import TaskView
from app.agents.shared.tasks import TaskContext
from app.integrations.llm_gateway import LlmGateway
from app.integrations.sandbox import SandboxClient

pytestmark = pytest.mark.eval

CSV = "region,revenue\nnorth,30\nsouth,10\neast,20\n"
TASK = (
    "Using the attached sales.csv, compute total revenue across all regions and "
    "identify the region with the highest revenue. Write result.json with a "
    "'metrics' object containing 'total_revenue' and 'top_region', and save a "
    "bar chart of revenue by region as chart.png."
)
CRITERIA = [
    "result.json reports total revenue 60",
    "The leading region is north",
    "chart.png is a valid PNG",
]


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
        model=settings.data_analyst_model or settings.groq_model,
        max_retries=settings.llm_max_retries,
        timeout=settings.llm_timeout_seconds,
    )


async def test_data_analyst_golden_task(docker_available: bool) -> None:
    gateway = _gateway()
    if gateway is None:
        pytest.skip("GROQ_API_KEY not set; golden-task eval needs real credentials")
    if not docker_available:
        pytest.skip("Docker not available; the sandboxed eval needs it")

    task = TaskView(
        id=uuid.uuid4(),
        title="Revenue by region",
        description=TASK,
        acceptance_criteria=list(CRITERIA),
        assigned_agent="data_analyst",
    )
    with tempfile.TemporaryDirectory(prefix="da-eval-") as tmp:
        dataset_path = Path(tmp) / "sales.csv"
        dataset_path.write_text(CSV, encoding="utf-8")
        sandbox = SandboxClient()
        try:
            outcome = await DataAnalystAgent(gateway, sandbox=sandbox).execute_task(
                task,
                TaskContext(
                    instruction=TASK,
                    supplied_context="",
                    datasets=[
                        {
                            "id": str(uuid.uuid4()),
                            "name": "sales.csv",
                            "path": str(dataset_path),
                        }
                    ],
                ),
            )
        finally:
            sandbox.close()

    drafts = {draft.name: draft for draft in outcome.artifacts}
    reports = [draft for draft in outcome.artifacts if draft.name == "report.json"]
    assert reports, "agent produced no report.json"
    report = reports[0].content

    # 1-2. The generated program ran in the sandbox and wrote a result.
    execution = report["execution"]
    assert execution["timed_out"] is False, execution
    assert execution["exit_code"] == 0, execution
    assert execution["result_present"] is True, execution
    assert execution["datasets"] == ["sales.csv"]
    assert RESULT_FILE in drafts

    # 3. The numbers prove the uploaded CSV was actually read by the program.
    serialized = json.dumps(report["result"]).lower()
    assert "60" in serialized, report["result"]
    assert "north" in serialized, report["result"]

    # 4. A real PNG chart was produced and preserved as an artifact.
    chart = drafts.get("chart.png")
    assert chart is not None, f"expected chart.png, got {sorted(drafts)}"
    assert chart.content["mime_type"] == "image/png"
    image = base64.b64decode(chart.content["data_base64"])
    assert image.startswith(b"\x89PNG\r\n\x1a\n")
    assert report["charts"][0]["name"] == "chart.png"

    # 5. The report states the sandbox limits and the captured evidence.
    assert all(note in report["limitations"] for note in DATA_LIMITATIONS)
    assert report["datasets"][0]["name"] == "sales.csv"
    assert outcome.summary.strip()
