"""Project CRUD endpoints. Thin controllers: delegate to ProjectService."""

from fastapi import APIRouter, HTTPException, Query, status

from app.schemas.project import ProjectCreate, ProjectList, ProjectRead
from app.services.projects import ProjectService

router = APIRouter(prefix="/api/projects", tags=["projects"])


@router.get("", response_model=ProjectList)
async def list_projects(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> ProjectList:
    return await ProjectService().list_projects(limit=limit, offset=offset)


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
async def create_project(data: ProjectCreate) -> ProjectRead:
    try:
        return await ProjectService().create_project(data)
    except ValueError as exc:  # service-level validation failures
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
