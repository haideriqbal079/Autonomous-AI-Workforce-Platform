"""Software Engineer agent: code generation behind the sandbox boundary."""

from __future__ import annotations

from typing import Any

from app.agents.orchestrator.scheduler import TaskView
from app.agents.shared.base import BaseAgent, LlmClientProtocol
from app.agents.shared.tasks import ArtifactDraft, TaskContext, TaskOutcome
from app.agents.software_engineer.graph import SoftwareState, build_software_graph
from app.integrations.sandbox import SandboxClient, get_sandbox_client


class SoftwareEngineerAgent(BaseAgent):
    name = "software_engineer"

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
        """``with_tracking`` must keep the injected sandbox (a rebuild that
        fell back to the process-wide client would silently bypass test
        doubles)."""
        return {"sandbox": self.sandbox}

    async def execute_task(self, task: TaskView, context: TaskContext) -> TaskOutcome:
        """Specialist seam: plan → code → sandbox execution → report.

        Produces one ``code_file`` artifact per generated file plus one
        ``report.json`` carrying the assembled execution evidence. The task
        completes even when the generated program fails — the mandatory review
        and QA gates decide whether the implementation is acceptable.

        On a gate-driven revision the bounded findings and the previous
        implementation are handed to the model as untrusted data, so it fixes
        the current work instead of starting from scratch."""
        graph = build_software_graph(self)
        initial: SoftwareState = {
            "instruction": context.get("instruction", task.title),
            "supplied_context": context.get("supplied_context", ""),
            "revision": context.get("revision", 0),
            "feedback": context.get("feedback", []),
            "prior_artifacts": [
                dict(artifact)
                for artifact in context.get("prior_artifacts", [])
            ],
        }
        final_state = await graph.ainvoke(initial)
        artifacts = [
            ArtifactDraft(name=file.path, kind="code_file", content=file.content)
            for file in final_state["code"].files
        ]
        artifacts.append(
            ArtifactDraft(name="report.json", kind="report", content=final_state["report"])
        )
        return TaskOutcome(summary=final_state["report"]["summary"], artifacts=artifacts)


def build_software_engineer(
    model: str | None = None,
    gateway: LlmClientProtocol | None = None,
    sandbox: SandboxClient | None = None,
) -> SoftwareEngineerAgent:
    """Registry builder: per-agent model, shared gateway, shared sandbox.

    ``gateway`` comes from the registry (application lifespan); tests may
    pass fakes for either dependency."""
    if gateway is None:
        from app.integrations.llm_gateway import get_llm_gateway

        gateway = get_llm_gateway()
    return SoftwareEngineerAgent(gateway, model=model, sandbox=sandbox)
