"""Code Reviewer agent: independent review of another agent's code.

Independence is structural, not prompted:

- a separate registry agent with its own name, model override and prompt — it
  never authors code, and artifacts it produced itself are refused as review
  input (it cannot approve its own work);
- it executes nothing (no sandbox handle), so it can never "verify" code by
  running it or pretend it did;
- with no reviewable code supplied it fails loudly (``ReviewInputError``)
  instead of returning a vacuous approval.

Outputs one ``review.json`` artifact (``kind="review"``) whose verdict and
counts are derived in code (see ``graph.report_node``), persisted by the
orchestration store like any other task output — so it shows up in the existing
artifact/event architecture with no orchestrator special-casing.
"""

from __future__ import annotations

from typing import Any

from app.agents.code_reviewer.graph import build_review_graph
from app.agents.code_reviewer.schemas import (
    CodeUnderReview,
    coverage_findings,
)
from app.agents.orchestrator.scheduler import TaskView
from app.agents.shared.base import BaseAgent, LlmClientProtocol
from app.agents.shared.errors import AgentExecutionError
from app.agents.shared.tasks import (
    ArtifactDraft,
    TaskArtifactView,
    TaskContext,
    TaskOutcome,
    implementation_rounds,
)


class ReviewInputError(AgentExecutionError):
    """The task supplied nothing this agent can legitimately review."""


class CodeReviewerAgent(BaseAgent):
    name = "code_reviewer"

    async def execute_task(self, task: TaskView, context: TaskContext) -> TaskOutcome:
        """Specialist seam: inspect dependency code artifacts → one review."""
        artifacts = context.get("artifacts", [])
        code_artifacts = [
            artifact
            for artifact in artifacts
            if artifact.get("kind") == "code_file"
            # Self-authorship guard: a reviewer never reviews its own output.
            and artifact.get("created_by") != self.name
        ]
        if not code_artifacts:
            raise ReviewInputError(
                "no code artifacts were supplied to review — refusing to return "
                "a review of code the reviewer never saw"
            )

        files, unreviewed = self._reviewable(code_artifacts)
        if not files:
            raise ReviewInputError(
                "no code artifact content was available to review (all oversized "
                "or unreadable) — refusing to return a vacuous review"
            )

        graph = build_review_graph(self)
        final_state = await graph.ainvoke(
            {
                "instruction": context.get("instruction", task.title),
                "supplied_context": context.get("supplied_context", ""),
                "files": files,
                "evidence": _execution_evidence(artifacts),
                # Could-not-read files become blocking findings, in code.
                "seed_findings": coverage_findings(unreviewed),
            }
        )
        report = final_state["report"]
        # Stamp which implementation rounds were actually inspected. Computed
        # from the supplied artifacts (never the model), so the orchestrator's
        # gate cannot apply this verdict to a newer implementation.
        report["implementation_rounds"] = implementation_rounds(artifacts)
        return TaskOutcome(
            summary=_summary_for(report),
            artifacts=[
                ArtifactDraft(name="review.json", kind="review", content=report)
            ],
        )

    @staticmethod
    def _reviewable(
        code_artifacts: list[TaskArtifactView],
    ) -> tuple[list[CodeUnderReview], list[str]]:
        """Split artifacts into reviewable files and names we could not read."""
        files: list[CodeUnderReview] = []
        unreviewed: list[str] = []
        for artifact in code_artifacts:
            content = artifact.get("content")
            name = artifact.get("name", "")
            if isinstance(content, str) and content.strip():
                files.append(CodeUnderReview(name=name, content=content))
            else:
                unreviewed.append(name)
        return files, unreviewed


def _execution_evidence(artifacts: list[TaskArtifactView]) -> list[dict[str, Any]]:
    """Sandbox evidence attached to the reviewed submission (copied, not inferred).

    The Software Engineer's ``report.json`` carries the real ``execution`` block;
    the reviewer is shown it verbatim so "it ran and exited 0" can never be an
    assumption.
    """
    evidence: list[dict[str, Any]] = []
    for artifact in artifacts:
        content = artifact.get("content")
        if artifact.get("kind") == "report" and isinstance(content, dict):
            execution = content.get("execution")
            if isinstance(execution, dict):
                evidence.append(
                    {"source": artifact.get("name", ""), "execution": execution}
                )
    return evidence


def _summary_for(report: dict[str, Any]) -> str:
    counts = report["counts"]
    return (
        f"Code review verdict: {report['verdict']} — "
        f"{counts['blocking']} blocking, {counts['non_blocking']} non-blocking "
        f"finding(s) across {len(report['reviewed_files'])} file(s)."
    )


def build_code_reviewer(
    model: str | None = None,
    gateway: LlmClientProtocol | None = None,
) -> CodeReviewerAgent:
    """Registry builder: per-agent model, shared gateway (no sandbox access)."""
    if gateway is None:
        from app.integrations.llm_gateway import get_llm_gateway

        gateway = get_llm_gateway()
    return CodeReviewerAgent(gateway, model=model)
