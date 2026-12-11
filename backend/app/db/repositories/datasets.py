"""Dataset repository: all uploaded-dataset DB access lives here."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Dataset


class DatasetRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        *,
        dataset_id: UUID,
        project_id: UUID,
        name: str,
        size_bytes: int,
        row_count: int | None,
        checksum: str,
        storage_path: str,
        uploaded_by: UUID | None,
    ) -> Dataset:
        dataset = Dataset(
            id=dataset_id,
            project_id=project_id,
            name=name,
            size_bytes=size_bytes,
            row_count=row_count,
            checksum=checksum,
            storage_path=storage_path,
            uploaded_by=uploaded_by,
        )
        self._session.add(dataset)
        await self._session.flush()
        return dataset

    async def get(self, dataset_id: UUID) -> Dataset | None:
        return await self._session.get(Dataset, dataset_id)

    async def select_for_project(self, project_id: UUID, ids: list[UUID]) -> list[Dataset]:
        if not ids:
            return []
        result = await self._session.execute(
            select(Dataset).where(
                Dataset.project_id == project_id,
                Dataset.id.in_(ids),
            )
        )
        return list(result.scalars())

    async def list_for_project(
        self, project_id: UUID, *, limit: int = 100, offset: int = 0
    ) -> tuple[list[Dataset], int]:
        stmt = (
            select(Dataset)
            .where(Dataset.project_id == project_id)
            .order_by(Dataset.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        rows = list((await self._session.execute(stmt)).scalars())
        total = (
            await self._session.execute(
                select(func.count()).select_from(Dataset).where(Dataset.project_id == project_id)
            )
        ).scalar_one()
        return rows, int(total)

    async def list_for_workflow(self, workflow_id: UUID) -> list[Dataset]:
        result = await self._session.execute(
            select(Dataset)
            .where(Dataset.workflow_id == workflow_id)
            .order_by(Dataset.created_at, Dataset.name)
        )
        return list(result.scalars())

    async def attach(self, dataset: Dataset, workflow_id: UUID) -> None:
        dataset.workflow_id = workflow_id
        await self._session.flush()
