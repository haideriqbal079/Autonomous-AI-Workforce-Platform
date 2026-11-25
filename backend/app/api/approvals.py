"""Approval endpoints: inbox listing + human decisions. Thin controllers."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.agents.shared.errors import AgentOutputError
from app.api.deps import PrincipalDep, require_permission
from app.core.permissions import Permission
from app.schemas.approval import (
    ApprovalDecisionRequest,
    ApprovalDecisionResponse,
    ApprovalListResponse,
    ApprovalRead,
)
from app.services.approvals import (
    ApprovalNotFoundError,
    ApprovalNotPendingError,
    ApprovalService,
    WorkflowNotWaitingError,
)
from app.services.workflows import WorkflowNotFoundError

router = APIRouter(prefix="/api/approvals", tags=["approvals"])


@router.get(
    "",
    response_model=ApprovalListResponse,
    dependencies=[Depends(require_permission(Permission.APPROVALS_READ))],
)
async def list_approvals(
    principal: PrincipalDep,
    status_filter: str | None = Query(default=None, alias="status"),
) -> ApprovalListResponse:
    """Approval inbox (optionally filtered by status; defaults to all)."""
    try:
        approvals = await ApprovalService().list_approvals(
            status_filter, principal=principal
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    items = [ApprovalRead.model_validate(a, from_attributes=True) for a in approvals]
    return ApprovalListResponse(items=items, total=len(items))


@router.post(
    "/{approval_id}/decision",
    response_model=ApprovalDecisionResponse,
    dependencies=[Depends(require_permission(Permission.APPROVALS_DECIDE))],
)
async def decide_approval(
    approval_id: UUID, data: ApprovalDecisionRequest, principal: PrincipalDep
) -> ApprovalDecisionResponse:
    """Decide a pending approval. Approving a plan may carry an edited plan
    (validated with the PM's semantic rules) that replaces the planned tasks."""
    try:
        decision = await ApprovalService().decide(approval_id, data, principal=principal)
    except ApprovalNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ApprovalNotPendingError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except WorkflowNotWaitingError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except WorkflowNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except AgentOutputError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    return decision
