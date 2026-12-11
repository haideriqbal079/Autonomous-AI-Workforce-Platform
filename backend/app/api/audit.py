"""Audit log viewer endpoint: append-only platform events, newest first.

Workflow-scoped events are 404-guarded by workflow ownership. Workspace events
(logins, role changes) carry no owner, so developers never see them; managers,
admins and viewers do.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import PrincipalDep, require_permission
from app.core.permissions import Permission
from app.schemas.observability import AuditEventList
from app.services.observability import ObservabilityService
from app.services.workflows import WorkflowNotFoundError

router = APIRouter(prefix="/api/audit", tags=["observability"])


@router.get(
    "",
    response_model=AuditEventList,
    dependencies=[Depends(require_permission(Permission.AUDIT_READ))],
)
async def list_audit_events(
    principal: PrincipalDep,
    workflow_id: Annotated[UUID | None, Query()] = None,
    actor: Annotated[str | None, Query(max_length=120)] = None,
    event_type: Annotated[str | None, Query(max_length=120)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditEventList:
    """Browse the audit trail with optional workflow/actor/event filters."""
    try:
        return await ObservabilityService().list_audit_events(
            workflow_id=workflow_id,
            actor=actor or None,
            event_type=event_type or None,
            limit=limit,
            offset=offset,
            principal=principal,
        )
    except WorkflowNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
