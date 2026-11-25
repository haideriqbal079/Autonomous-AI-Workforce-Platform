"""Project repository: all project DB access lives here (REPO_STRUCTURE boundary rule)."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Project


class ProjectRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list(
        self, limit: int = 100, offset: int = 0, *, owner_id: UUID | None = None
    ) -> tuple[list[Project], int]:
        conditions = [] if owner_id is None else [Project.owner_id == owner_id]
        stmt = (
            select(Project)
            .where(*conditions)
            .order_by(Project.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        projects = list((await self._session.execute(stmt)).scalars().all())
        total = (
            await self._session.execute(
                select(func.count()).select_from(Project).where(*conditions)
            )
        ).scalar_one()
        return projects, total

    async def get(self, project_id: UUID) -> Project | None:
        return await self._session.get(Project, project_id)

    async def create(
        self, name: str, description: str | None, owner_id: UUID | None = None
    ) -> Project:
        project = Project(name=name, description=description, owner_id=owner_id)
        self._session.add(project)
        await self._session.flush()
        await self._session.refresh(project)
        return project
