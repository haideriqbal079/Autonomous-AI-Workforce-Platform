"""Workflow lifecycle API schemas (mirrored by the frontend TS types)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.research import LlmUsage


class WorkflowCreateRequest(BaseModel):
    """Create a research workflow: rows first, then enqueue the worker task."""

    project_id: UUID
    goal: str = Field(min_length=10, max_length=4000)
    # User-supplied information the agent may cite as external evidence; stored
    # on the workflow (never logged) so a restarted run can rebuild its input.
    context: str = Field(default="", max_length=8000)


class WorkflowCreatedResponse(BaseModel):
    workflow_id: UUID
    task_id: UUID
    status: str


class TaskRead(BaseModel):
    id: UUID
    title: str
    status: str
    assigned_agent: str
    attempt: int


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


class WorkflowDetailResponse(BaseModel):
    id: UUID
    project_id: UUID
    goal: str
    status: str
    tasks: list[TaskRead]
    agent_runs: list[AgentRunRead]
    artifacts: list[ArtifactRead]
    usage: LlmUsage
    # True while a worker owns the distributed lock — drives the UI's resume hint.
    lock_held: bool


class WorkflowEventMessage(BaseModel):
    """One event frame on the WebSocket (audit replay and live share the shape)."""

    id: str
    event_type: str
    payload: dict[str, Any]
    created_at: datetime | str
