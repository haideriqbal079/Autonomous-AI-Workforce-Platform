"""Approval API schemas (mirrored by the frontend TS types)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field


class ApprovalRead(BaseModel):
    """One row of the approval inbox."""

    id: UUID
    workflow_id: UUID
    task_id: UUID | None
    action: str
    payload_ref: str | None
    status: str
    requested_at: datetime
    decided_at: datetime | None
    reason: str | None


class ApprovalListResponse(BaseModel):
    items: list[ApprovalRead]
    total: int


class ApprovalDecisionRequest(BaseModel):
    """Approve or reject a pending approval.

    For plan approvals, ``edited_plan`` optionally carries a user-edited task
    DAG (same shape the Project Manager produces); it is validated with the
    same semantic rules before it replaces the planned tasks.
    """

    decision: Literal["approved", "rejected"]
    reason: str = Field(default="", max_length=2000)
    edited_plan: dict[str, Any] | None = None


class ApprovalDecisionResponse(BaseModel):
    approval_id: UUID
    status: str
    workflow_id: UUID
    workflow_status: str
    plan_revision: int | None = None
