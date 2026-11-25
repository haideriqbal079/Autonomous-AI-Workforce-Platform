"""Domain service for projects. Routers delegate here; only this layer decides business rules."""

import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import log_extra
from app.core.permissions import Principal
from app.db.models import User
from app.db.repositories.projects import ProjectRepository
from app.db.session import get_session_factory
from app.schemas.project import ProjectCreate, ProjectList, ProjectRead

logger = logging.getLogger(__name__)
# In-process callers without a request principal (worker/tests) still need an
# honest FK owner. The API always passes the authenticated user's id instead.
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
    async def list_projects(
        self,
        limit: int = 100,
        offset: int = 0,
        *,
        principal: Principal | None = None,
    ) -> ProjectList:
        # Developers see only the projects they own; admin/manager/viewer see
        # the whole workspace (read-only for viewers).
        owner_id = None
        if principal is not None and not principal.sees_whole_workspace:
            owner_id = principal.id
        async with get_session_factory()() as session:
            projects, total = await ProjectRepository(session).list(
                limit=limit, offset=offset, owner_id=owner_id
            )
            return ProjectList(items=[ProjectRead.model_validate(p) for p in projects], total=total)

    async def create_project(
        self, data: ProjectCreate, *, principal: Principal | None = None
    ) -> ProjectRead:
        async with get_session_factory()() as session:
            owner_id = principal.id if principal is not None else await _ensure_owner_id(session)
            project = await ProjectRepository(session).create(
                name=data.name, description=data.description, owner_id=owner_id
            )
            await session.commit()
            logger.info(
                "project created",
                extra=log_extra(
                    project_id=str(project.id),
                    name=data.name,
                    owner_id=str(owner_id),
                ),
            )
            return ProjectRead.model_validate(project)
