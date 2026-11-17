"""Domain service for projects. Routers delegate here; only this layer decides business rules."""

import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import log_extra
from app.db.models import User
from app.db.repositories.projects import ProjectRepository
from app.db.session import get_session_factory
from app.schemas.project import ProjectCreate, ProjectList, ProjectRead

logger = logging.getLogger(__name__)
# Phase 0: no auth yet (JWT lands in Phase 1). Rows get a dedicated sentinel
# owner so the FK is honest; see ROADMAP.md change note.
SYSTEM_OWNER_EMAIL = "system@workforce.local"


async def _ensure_owner_id(session: AsyncSession) -> UUID:
    """Return the id of the system user, creating it once, inside the caller's transaction."""
    result = await session.execute(select(User).where(User.email == SYSTEM_OWNER_EMAIL))
    user = result.scalar_one_or_none()
    if user is None:
        user = User(email=SYSTEM_OWNER_EMAIL, role="admin", hashed_password=None)
        session.add(user)
        await session.flush()
    return user.id


class ProjectService:
    async def list_projects(self, limit: int = 100, offset: int = 0) -> ProjectList:
        async with get_session_factory()() as session:
            projects, total = await ProjectRepository(session).list(limit=limit, offset=offset)
            return ProjectList(items=[ProjectRead.model_validate(p) for p in projects], total=total)

    async def create_project(self, data: ProjectCreate) -> ProjectRead:
        async with get_session_factory()() as session:
            owner_id = await _ensure_owner_id(session)
            project = await ProjectRepository(session).create(
                name=data.name, description=data.description, owner_id=owner_id
            )
            await session.commit()
            logger.info(
                "project created",
                extra=log_extra(project_id=str(project.id), name=data.name),
            )
            return ProjectRead.model_validate(project)
