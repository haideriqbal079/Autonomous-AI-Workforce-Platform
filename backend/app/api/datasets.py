"""Dataset upload/list endpoints (Data Analyst inputs).

Thin controllers over :class:`DatasetService`: ownership is checked against the
project, uploads are validated as UTF-8 CSV text, and the stored bytes are
written under an id-derived path. Multipart is deliberately not used, so the
API keeps its existing dependency set.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import PrincipalDep, require_permission
from app.core.permissions import Permission
from app.schemas.dataset import DatasetCreateRequest, DatasetList, DatasetRead
from app.services.datasets import (
    DatasetNotFoundError,
    DatasetService,
    DatasetValidationError,
)

router = APIRouter(prefix="/api/datasets", tags=["datasets"])


@router.post(
    "",
    response_model=DatasetRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permission(Permission.ANALYTICS_RUN))],
)
async def upload_dataset(
    data: DatasetCreateRequest, principal: PrincipalDep
) -> DatasetRead:
    try:
        return await DatasetService().upload(data, principal=principal)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DatasetValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc


@router.get(
    "",
    response_model=DatasetList,
    dependencies=[Depends(require_permission(Permission.ANALYTICS_READ))],
)
async def list_datasets(
    principal: PrincipalDep,
    project_id: Annotated[UUID, Query()],
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DatasetList:
    try:
        return await DatasetService().list_datasets(
            project_id, limit=limit, offset=offset, principal=principal
        )
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
