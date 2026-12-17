"""Workflow lifecycle API schemas (mirrored by the frontend TS types)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.dataset import DatasetRead
from app.schemas.research import LlmUsage


class WorkflowCreateRequest(BaseModel):
    """Create a research/analytics workflow: rows first, then enqueue the worker.

    ``dataset_ids`` are project-owned CSVs uploaded through ``POST /api/datasets``.
    They are validated and attached to this workflow inside the create
    transaction; the worker then hands them to Data Analyst tasks by name/path.
    """

    project_id: UUID
    goal: str = Field(min_length=10, max_length=4000)
    # User-supplied information the agent may cite as external evidence; stored
    # on the workflow (never logged) so a restarted run can rebuild its input.
    context: str = Field(default="", max_length=8000)
    dataset_ids: list[UUID] = Field(default_factory=list)


class WorkflowCreatedResponse(BaseModel):
    workflow_id: UUID
    # None until the Project Manager's plan creates tasks (Phase 2 lifecycle).
    task_id: UUID | None = None
    status: str


class TaskRead(BaseModel):
    id: UUID
    title: str
    status: str
    assigned_agent: str
    attempt: int
    description: str | None = None
    acceptance_criteria: list[str] = []
    depends_on: list[UUID] = []


class PlanRead(BaseModel):
    """The workflow's current plan artifact (PM's task DAG by reference)."""

    revision: int
    path: str
    summary: str | None = None


class AgentRunRead(BaseModel):
    id: UUID
    agent: str
    status: str
    started_at: datetime | None
    finished_at: datetime | None
    error: str | None
    token_usage: dict[str, Any]


class ArtifactRead(BaseModel):
    id: UUID
    kind: str
    path: str
    summary: str | None
    created_by_agent: str | None
    # Producing task attempt (1 for the first implementation). Enables the UI to
    # offer a diff against the previous attempt.
    version: int = 1


class ArtifactVersionRead(BaseModel):
    id: UUID
    version: int
    kind: str
    path: str
    summary: str | None
    created_by_agent: str | None


class ArtifactContentResponse(BaseModel):
    """One artifact's JSON payload (charts carry base64 PNG bytes)."""

    id: UUID
    kind: str
    path: str
    summary: str | None
    created_by_agent: str | None
    version: int
    content: Any


class ArtifactDiffResponse(BaseModel):
    """Unified diff between an artifact and the previous attempt of the same file."""

    artifact: ArtifactVersionRead
    previous: ArtifactVersionRead | None
    diff: str
    truncated: bool
    # Set when there is nothing to diff (no earlier version, unreadable payload).
    unavailable_reason: str | None = None


class WorkflowDetailResponse(BaseModel):
    id: UUID
    project_id: UUID
    goal: str
    status: str
    tasks: list[TaskRead]
    plan: PlanRead | None = None
    agent_runs: list[AgentRunRead]
    artifacts: list[ArtifactRead]
    datasets: list[DatasetRead] = []
    usage: LlmUsage
    # Deterministic per-workflow observability trace id (links every LLM/tool
    # call and audit row to the same trace in the UI).
    trace_id: str | None = None
    # True while a worker owns the distributed lock — drives the UI's resume hint.
    lock_held: bool


class WorkflowSummaryRead(BaseModel):
    """Compact workflow row used by the signed-in tasks list."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    goal: str
    status: str
    created_at: datetime
    updated_at: datetime


class WorkflowListResponse(BaseModel):
    items: list[WorkflowSummaryRead]
    total: int


class WorkflowEventMessage(BaseModel):
    """One event frame on the WebSocket (audit replay and live share the shape)."""

    id: str
    event_type: str
    payload: dict[str, Any]
    created_at: datetime | str
