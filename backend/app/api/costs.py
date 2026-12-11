"""Cost dashboard endpoint: workspace and per-workflow LLM spend.

Figures come from persisted ``llm_calls`` rows only. Roles without a workspace
view (developer) are scoped to their own projects, matching every other read.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import PrincipalDep, require_permission
from app.core.permissions import Permission
from app.schemas.observability import CostSummary
from app.services.observability import ObservabilityService
from app.services.workflows import WorkflowNotFoundError

router = APIRouter(prefix="/api/costs", tags=["observability"])


@router.get(
    "",
    response_model=CostSummary,
    dependencies=[Depends(require_permission(Permission.METRICS_READ))],
)
async def get_costs(
    principal: PrincipalDep,
    workflow_id: Annotated[UUID | None, Query()] = None,
) -> CostSummary:
    """Workspace cost rollup, or one workflow's rollup when ``workflow_id`` is set."""
    try:
        return await ObservabilityService().cost_summary(
            workflow_id=workflow_id, principal=principal
        )
    except WorkflowNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
