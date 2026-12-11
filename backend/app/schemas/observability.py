"""Observability API schemas: cost rollups, audit events and workflow traces.

Mirrored by the frontend TS types (``frontend/src/api/client.ts``). Every cost
value is computed from persisted ``llm_calls`` rows; a call whose model has no
configured price contributes ``unpriced_calls`` instead of a guessed cost.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel


class CostBreakdown(BaseModel):
    """One aggregation bucket (model, agent or workflow)."""

    key: str
    label: str | None = None
    calls: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cost_usd: float
    unpriced_calls: int = 0


class CostSummary(BaseModel):
    """Per-workflow or workspace-wide LLM cost summary."""

    scope: str  # "workflow" | "workspace"
    workflow_id: UUID | None = None
    calls: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cost_usd: float
    unpriced_calls: int = 0
    by_model: list[CostBreakdown] = []
    by_agent: list[CostBreakdown] = []
    by_workflow: list[CostBreakdown] = []


class AuditEventRead(BaseModel):
    id: UUID
    workflow_id: UUID | None
    actor: str
    event_type: str
    payload: dict[str, Any]
    trace_id: str | None
    created_at: datetime


class AuditEventList(BaseModel):
    items: list[AuditEventRead]
    total: int


class LlmCallRead(BaseModel):
    id: UUID
    agent_run_id: UUID | None
    workflow_id: UUID | None
    provider: str | None
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cost_usd: float | None
    latency_ms: int | None
    status: str
    error: str | None
    trace_id: str | None
    span_id: str | None
    parent_span_id: str | None
    created_at: datetime


class ToolCallRead(BaseModel):
    id: UUID
    agent_run_id: UUID
    tool_name: str
    args_digest: str | None
    result_status: str
    duration_ms: int | None
    trace_id: str | None
    span_id: str | None
    parent_span_id: str | None
    created_at: datetime


class WorkflowTrace(BaseModel):
    """Every persisted step of one workflow, linked by its deterministic trace id."""

    workflow_id: UUID
    trace_id: str
    llm_calls: list[LlmCallRead]
    tool_calls: list[ToolCallRead]
    audit_events: list[AuditEventRead]
