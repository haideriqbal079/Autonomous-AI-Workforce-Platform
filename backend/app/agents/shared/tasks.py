"""Task dispatch contract: how the orchestrator talks to specialist agents.

The supervisor graph dispatches every task through ``BaseAgent.execute_task``
— resolved from the registry by the task's ``assigned_agent`` — and receives
a ``TaskOutcome`` back. Adding a specialist therefore means: a registry
builder whose agent implements ``execute_task`` (docs/ARCHITECTURE.md §3/§5).
The orchestrator holds no agent-specific knowledge: artifact formats, file
names and kinds are declared by the agent, validated here, and persisted
generically by the orchestration store.
"""

from __future__ import annotations

import json
import shlex
from collections.abc import Sequence
from typing import Any, Literal, TypedDict

from pydantic import BaseModel, Field, field_validator

# docs/DATA_MODEL.md `artifacts.kind`.
ArtifactKind = Literal["code_file", "report", "qa_report", "review", "data", "other"]
ARTIFACT_KINDS: tuple[str, ...] = (
    "code_file",
    "report",
    "qa_report",
    "review",
    "data",
    "other",
)


def validate_artifact_name(value: str) -> str:
    """Reject anything that is not a plain file name (shared by all agents'
    draft/file schemas: one flat file per artifact, no directories)."""
    if value != value.strip() or "/" in value or "\\" in value or value in (".", ".."):
        raise ValueError("artifact name must be a plain file name (no separators)")
    return value


def coerce_text(value: Any) -> Any:
    """Accept a list of sentences where the schema types a single string.

    Models occasionally narrate a string field as a bullet list; joining it
    keeps the content instead of failing the whole structured response.
    """
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return "; ".join(item.strip() for item in value if item.strip())
    return value


def coerce_text_list(value: Any) -> Any:
    """Accept a single string where the schema types ``list[str]``."""
    if isinstance(value, str):
        text = value.strip()
        return [text] if text else []
    return value


def coerce_argv(value: Any) -> Any:
    """Accept a shell-ish command string where the schema types ``list[str]``."""
    if isinstance(value, str) and value.strip():
        return shlex.split(value, posix=True)
    return value


class TaskArtifactView(TypedDict, total=False):
    """One dependency artifact handed to a specialist for this attempt.

    Artifacts travel **by reference** (``artifact_id`` / ``path``) plus a
    bounded inline ``content`` for small payloads — ARCHITECTURE §4: "artifact
    summaries, not full dumps, unless the artifact is small". ``content`` is
    ``None`` when the payload exceeds the configured context cap (or cannot be
    read), so a consumer must never assume it is present.

    ``task_id``/``version`` identify the producing task and its attempt: gate
    consumers (review/QA) stamp the implementation rounds they actually
    inspected into their report, so a verdict can never be applied to a newer
    implementation than the one it judged.
    """

    artifact_id: str
    task_id: str
    name: str
    kind: str
    summary: str
    path: str
    created_by: str
    version: int
    content: Any


class DatasetView(TypedDict, total=False):
    """One uploaded CSV attached to the workflow (worker-facing reference).

    ``path`` is the server-side storage path; it is never included in prompts
    (only ``name``/``id`` are), and the file is copied into the sandbox
    workspace by the Data Analyst under its plain name.
    """

    id: str
    name: str
    path: str


class TaskContext(TypedDict, total=False):
    """What a dispatched specialist receives for one task attempt.

    ``supplied_context`` is the prompt-safe summary block; ``artifacts`` are
    this task's dependency outputs (see :class:`TaskArtifactView`) for
    specialists that must inspect actual payloads (e.g. a code reviewer).

    ``revision``/``feedback``/``prior_artifacts`` are populated when the
    orchestrator re-dispatches an implementation after a review or QA verdict
    asked for changes: the bounded findings that triggered the revision and
    the implementation's own latest outputs, so the specialist revises the
    current work instead of starting over.

    ``datasets`` are the workflow's attached CSVs (Data Analyst tasks only);
    ``workflow_id``/``task_id``/``agent_run_id`` scope tool-call auditing and
    observability to the exact attempt.
    """

    instruction: str
    supplied_context: str
    artifacts: list[TaskArtifactView]
    revision: int
    feedback: list[dict[str, Any]]
    prior_artifacts: list[TaskArtifactView]
    datasets: list[DatasetView]
    workflow_id: str
    task_id: str
    agent_run_id: str


def implementation_rounds(
    artifacts: Sequence[TaskArtifactView], *, kind: str = "code_file"
) -> list[dict[str, Any]]:
    """Which implementation attempts an artifact set came from.

    Computed from the artifacts actually supplied (never from model output):
    gate agents record this in their report so the orchestrator can refuse a
    verdict that was produced against an older implementation attempt.
    Artifacts without ``task_id``/``version`` (by-reference only) contribute
    nothing rather than a guess.
    """
    rounds: dict[str, int] = {}
    for artifact in artifacts:
        if artifact.get("kind") != kind:
            continue
        task_id = artifact.get("task_id")
        version = artifact.get("version")
        if not task_id or not isinstance(version, int):
            continue
        rounds[str(task_id)] = max(rounds.get(str(task_id), 0), version)
    return [
        {"task_id": task_id, "attempt": attempt}
        for task_id, attempt in sorted(rounds.items())
    ]


def bounded_artifact_content(content: Any, *, max_chars: int) -> Any | None:
    """Return ``content`` only when its JSON form fits ``max_chars``.

    Context discipline is enforced here, in one place: oversized (or
    non-serializable) payloads are passed by reference only, never inlined
    into a prompt.
    """
    try:
        size = len(json.dumps(content, ensure_ascii=False, default=str))
    except (TypeError, ValueError):
        return None
    return content if size <= max_chars else None


class ArtifactDraft(BaseModel):
    """One output file an agent proposes to persist (name is file-only).

    ``content`` is the JSON-serializable payload written to disk; ``summary``
    overrides the artifact row's prompt-safe summary (defaults to the
    outcome's)."""

    name: str = Field(min_length=1)
    kind: ArtifactKind = "other"
    content: Any
    summary: str | None = None

    @field_validator("name")
    @classmethod
    def _plain_file_name(cls, value: str) -> str:
        return validate_artifact_name(value)


class TaskOutcome(BaseModel):
    """Structured result of one executed task.

    ``summary`` is the prompt-safe text downstream tasks receive as context
    (context discipline: summaries, never full payloads)."""

    summary: str = Field(min_length=1)
    artifacts: list[ArtifactDraft] = Field(default_factory=list)
