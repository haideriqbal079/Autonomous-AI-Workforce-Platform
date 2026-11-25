"""User repository: all ``users`` table access lives here (REPO_STRUCTURE rule)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, user_id: UUID) -> User | None:
        return await self._session.get(User, user_id)

    async def get_by_email(self, email: str) -> User | None:
        """Case-insensitive lookup (email addresses are stored lowercase)."""
        stmt = select(User).where(func.lower(User.email) == email.strip().lower())
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list(self, limit: int = 100, offset: int = 0) -> tuple[list[User], int]:
        stmt = select(User).order_by(User.created_at).limit(limit).offset(offset)
        users = list((await self._session.execute(stmt)).scalars().all())
        total = (await self._session.execute(select(func.count()).select_from(User))).scalar_one()
        return users, int(total)

    async def count(self) -> int:
        return int(
            (await self._session.execute(select(func.count()).select_from(User))).scalar_one()
        )

    async def count_active_admins(self) -> int:
        stmt = (
            select(func.count())
            .select_from(User)
            .where(User.role == "admin", User.is_active.is_(True))
        )
        return int((await self._session.execute(stmt)).scalar_one())

    async def create(
        self, *, email: str, hashed_password: str | None, role: str
    ) -> User:
        user = User(
            email=email.strip().lower(),
            hashed_password=hashed_password,
            role=role,
            is_active=True,
        )
        self._session.add(user)
        await self._session.flush()
        return user

    async def set_password(self, user: User, hashed_password: str) -> User:
        user.hashed_password = hashed_password
        await self._session.flush()
        return user

    async def set_role(self, user: User, role: str) -> User:
        user.role = role
        await self._session.flush()
        return user

    async def set_active(self, user: User, is_active: bool) -> User:
        user.is_active = is_active
        await self._session.flush()
        return user

    async def touch_login(self, user: User) -> User:
        user.last_login_at = datetime.now(UTC)
        await self._session.flush()
        return user
