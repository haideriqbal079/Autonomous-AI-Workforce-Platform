"""QA Engineer agent: independent, sandboxed verification of submitted code.

Independence and honesty are structural, not prompted:

- it receives the implementation through the same generalized dispatch as every
  other specialist, and runs it **only** through ``SandboxClient`` — never
  in-process, never on the host;
- it has no ability to write or edit code (no file-writing tools, and its
  command allowlist rejects ``python -c``), so it can only verify;
- the Software Engineer's self-reported results are carried as *claims* and
  never become QA evidence;
- with nothing to verify it fails loudly (``QaInputError``) rather than
  returning a vacuous pass.

Outputs one ``qa_report.json`` artifact (``kind="qa_report"``) whose verdict,
test counts and criteria alignment are derived in code (see
``graph.report_node``), persisted by the orchestration store exactly like any
other task output.
"""

from __future__ import annotations

from typing import Any

from app.agents.orchestrator.scheduler import TaskView
from app.agents.qa_engineer.graph import build_qa_graph
from app.agents.qa_engineer.schemas import SubmissionFile
from app.agents.shared.base import BaseAgent, LlmClientProtocol
from app.agents.shared.errors import AgentExecutionError
from app.agents.shared.tasks import (
    ArtifactDraft,
    TaskArtifactView,
    TaskContext,
    TaskOutcome,
    implementation_rounds,
)
from app.integrations.sandbox import SandboxClient, get_sandbox_client


class QaInputError(AgentExecutionError):
    """The task supplied nothing this agent can legitimately verify."""


class QaEngineerAgent(BaseAgent):
    name = "qa_engineer"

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
        """``with_tracking`` must keep the injected sandbox (a rebuild that fell
        back to the process-wide client would silently bypass test doubles)."""
        return {"sandbox": self.sandbox}

    async def execute_task(self, task: TaskView, context: TaskContext) -> TaskOutcome:
        """Specialist seam: inspect dependency code → sandboxed test runs → report."""
        artifacts = context.get("artifacts", [])
        code_artifacts = [
            artifact
            for artifact in artifacts
            if artifact.get("kind") == "code_file"
            # Self-authorship guard: QA never certifies its own output.
            and artifact.get("created_by") != self.name
        ]
        if not code_artifacts:
            raise QaInputError(
                "no code artifacts were supplied to verify — refusing to report "
                "QA results for an implementation the agent never received"
            )

        files, unreviewable = self._submission(code_artifacts)
        if not files:
            raise QaInputError(
                "no code artifact content was available to verify (all oversized "
                "or unreadable) — refusing to produce a vacuous QA result"
            )

        graph = build_qa_graph(self)
        final_state = await graph.ainvoke(
            {
                "instruction": context.get("instruction", task.title),
                "supplied_context": context.get("supplied_context", ""),
                "criteria": list(task.acceptance_criteria),
                "files": files,
                # Claims, never evidence: shown to the model as unverified.
                "claimed_evidence": _claimed_evidence(artifacts),
            }
        )
        report = final_state["report"]
        if unreviewable:
            report["unreviewable_files"] = unreviewable
        # Stamp which implementation rounds were actually executed against.
        # Computed from the supplied artifacts (never the model), so a passing
        # verdict can never be applied to a newer implementation.
        report["implementation_rounds"] = implementation_rounds(artifacts)
        return TaskOutcome(
            summary=_summary_for(report),
            artifacts=[
                ArtifactDraft(name="qa_report.json", kind="qa_report", content=report)
            ],
        )

    @staticmethod
    def _submission(
        code_artifacts: list[TaskArtifactView],
    ) -> tuple[list[SubmissionFile], list[str]]:
        """Split code artifacts into submission files and names we could not read."""
        files: list[SubmissionFile] = []
        unreviewable: list[str] = []
        for artifact in code_artifacts:
            content = artifact.get("content")
            name = artifact.get("name", "")
            if isinstance(content, str) and content.strip():
                files.append(SubmissionFile(name=name, content=content))
            else:
                unreviewable.append(name)
        return files, unreviewable


def _claimed_evidence(artifacts: list[TaskArtifactView]) -> list[dict[str, Any]]:
    """The Software Engineer's self-reported execution — explicitly untrusted.

    Recorded so QA can point out discrepancies, never used as verification.
    """
    claims: list[dict[str, Any]] = []
    for artifact in artifacts:
        content = artifact.get("content")
        if artifact.get("kind") == "report" and isinstance(content, dict):
            execution = content.get("execution")
            if isinstance(execution, dict):
                claims.append(
                    {
                        "source": artifact.get("name", ""),
                        "claimed_execution": execution,
                    }
                )
    return claims


def _summary_for(report: dict[str, Any]) -> str:
    verdict = report["verdict"]
    executed = report["tests_executed"]
    failed = report["tests_failed"]
    commands = report["commands_executed"]
    if verdict == "blocked":
        infrastructure = report.get("infrastructure_errors") or []
        if infrastructure:
            return (
                f"QA blocked: {len(infrastructure)} sandbox infrastructure error(s); "
                f"{executed} test(s) executed across {commands} command(s)."
            )
        if not commands:
            return (
                "QA blocked: no executable tests were identified in the submission."
            )
        return (
            f"QA blocked: {executed} test(s) executed but the acceptance criteria "
            "are not covered by that evidence."
        )
    if verdict == "failed":
        return (
            f"QA failed: {failed} of {executed} test(s) failed across "
            f"{commands} command(s)."
        )
    return (
        f"QA passed: {executed} test(s) executed, all passed across "
        f"{commands} command(s)."
    )


def build_qa_engineer(
    model: str | None = None,
    gateway: LlmClientProtocol | None = None,
    sandbox: SandboxClient | None = None,
) -> QaEngineerAgent:
    """Registry builder: per-agent model, shared gateway, shared sandbox."""
    if gateway is None:
        from app.integrations.llm_gateway import get_llm_gateway

        gateway = get_llm_gateway()
    return QaEngineerAgent(gateway, model=model, sandbox=sandbox)
