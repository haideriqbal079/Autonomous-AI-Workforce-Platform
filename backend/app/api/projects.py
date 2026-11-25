"""Project CRUD endpoints. Thin controllers: delegate to ProjectService."""

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import PrincipalDep, require_permission
from app.core.permissions import Permission
from app.schemas.project import ProjectCreate, ProjectList, ProjectRead
from app.services.projects import ProjectService

router = APIRouter(prefix="/api/projects", tags=["projects"])


@router.get(
    "",
    response_model=ProjectList,
    dependencies=[Depends(require_permission(Permission.PROJECTS_READ))],
)
async def list_projects(
    principal: PrincipalDep,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> ProjectList:
    return await ProjectService().list_projects(
        limit=limit, offset=offset, principal=principal
    )


@router.post(
    "",
    response_model=ProjectRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permission(Permission.PROJECTS_WRITE))],
)
async def create_project(data: ProjectCreate, principal: PrincipalDep) -> ProjectRead:
    try:
        return await ProjectService().create_project(data, principal=principal)
    except ValueError as exc:  # service-level validation failures
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
