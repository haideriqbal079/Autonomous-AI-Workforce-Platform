"""Data Analyst agent: analysis programs behind the sandbox boundary."""

from __future__ import annotations

from typing import Any

from app.agents.data_analyst.graph import DataState, build_data_graph
from app.agents.data_analyst.schemas import RESULT_FILE
from app.agents.orchestrator.scheduler import TaskView
from app.agents.shared.base import BaseAgent, LlmClientProtocol
from app.agents.shared.tasks import ArtifactDraft, TaskContext, TaskOutcome
from app.integrations.sandbox import SandboxClient, get_sandbox_client


class DataAnalystAgent(BaseAgent):
    name = "data_analyst"

    def __init__(
        self,
        gateway: LlmClientProtocol,
        *,
        model: str | None = None,
        temperature: float = 0.2,
        sandbox: SandboxClient | None = None,
    ) -> None:
        super().__init__(gateway, model=model, temperature=temperature)
        # Injectable for tests; production gets the process-wide client.
        self.sandbox = sandbox if sandbox is not None else get_sandbox_client()

    def _extra_init_kwargs(self) -> dict[str, Any]:
        """``with_tracking`` must keep the injected sandbox (see SoftwareEngineer)."""
        return {"sandbox": self.sandbox}

    async def execute_task(self, task: TaskView, context: TaskContext) -> TaskOutcome:
        """Specialist seam: plan → inspect → code → sandbox execution → report.

        Produces one ``code_file`` artifact per generated file, one ``data``
        artifact per chart (base64 PNG) plus ``result.json``, and one
        ``report.json`` carrying the code-assembled evidence.
        """
        graph = build_data_graph(self)
        initial: DataState = {
            "instruction": context.get("instruction", task.title),
            "supplied_context": context.get("supplied_context", ""),
            "datasets": [dict(dataset) for dataset in context.get("datasets", [])],
            "workflow_id": context.get("workflow_id", ""),
            "task_id": context.get("task_id", ""),
            "agent_run_id": context.get("agent_run_id", ""),
        }
        final_state = await graph.ainvoke(initial)
        artifacts = [
            ArtifactDraft(name=file.path, kind="code_file", content=file.content)
            for file in final_state["code"].files
        ]
        for chart in final_state.get("charts", []):
            artifacts.append(
                ArtifactDraft(
                    name=chart["name"],
                    kind="data",
                    content={
                        "mime_type": chart["mime_type"],
                        "title": chart["title"],
                        "kind": chart["kind"],
                        "data_base64": chart["data_base64"],
                    },
                    summary=f"Chart: {chart['title']}",
                )
            )
        result = final_state.get("result")
        artifacts.append(
            ArtifactDraft(
                name=RESULT_FILE,
                kind="data",
                content=(
                    result
                    if result is not None
                    else {"error": final_state["execution"].get("result_error")}
                ),
            )
        )
        report = final_state["report"]
        artifacts.append(
            ArtifactDraft(name="report.json", kind="report", content=report)
        )
        return TaskOutcome(summary=report["summary"], artifacts=artifacts)


def build_data_analyst(
    model: str | None = None,
    gateway: LlmClientProtocol | None = None,
    sandbox: SandboxClient | None = None,
) -> DataAnalystAgent:
    """Registry builder: per-agent model, shared gateway, shared sandbox."""
    if gateway is None:
        from app.integrations.llm_gateway import get_llm_gateway

        gateway = get_llm_gateway()
    return DataAnalystAgent(gateway, model=model, sandbox=sandbox)
