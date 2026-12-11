"""Dataset service: validate, persist and attach uploaded analytics CSVs.

Security boundaries:

- only the project owner (or a workspace-wide role) may upload/list;
- dataset names are plain file names (no separators/traversal);
- only UTF-8 CSV text is accepted, capped by ``analytics_max_upload_mb``;
- bytes are written under ``analytics_upload_dir/<project>/<dataset-id>.csv``
  with an id-derived name, so a malicious upload can never choose a path.
"""

from __future__ import annotations

import csv
import hashlib
import io
import logging
from pathlib import Path
from uuid import UUID, uuid4

from app.core.config import get_settings
from app.core.logging import log_extra
from app.core.permissions import Principal, can_access_owned
from app.db.models import Dataset
from app.db.repositories.datasets import DatasetRepository
from app.db.repositories.projects import ProjectRepository
from app.db.repositories.research import ResearchRunRepository
from app.db.session import get_session_factory
from app.schemas.dataset import DatasetCreateRequest, DatasetList, DatasetRead

logger = logging.getLogger(__name__)


class DatasetNotFoundError(Exception):
    """The project or dataset does not exist / is not accessible."""


class DatasetValidationError(Exception):
    """The upload is not a supported dataset."""


class DatasetAttachError(Exception):
    """A dataset cannot be attached to the requested workflow."""


def _clean_filename(filename: str) -> str:
    name = filename.strip()
    if (
        not name
        or name != Path(name).name
        or "/" in name
        or "\\" in name
        or name in (".", "..")
    ):
        raise DatasetValidationError("filename must be a plain file name")
    if not name.lower().endswith(".csv"):
        raise DatasetValidationError("only UTF-8 CSV files are supported")
    if len(name) > 255:
        raise DatasetValidationError("filename is too long")
    return name


def _csv_stats(content: str) -> tuple[int, int]:
    """Return ``(row_count, column_count)`` for the CSV body.

    A header is mandatory. The file is parsed with the stdlib CSV reader so
    quoted newlines do not inflate the row count; malformed files are rejected
    before they ever reach the data sandbox.
    """
    try:
        reader = csv.reader(io.StringIO(content, newline=""))
        header = next(reader, None)
        if not header or not any(cell.strip() for cell in header):
            raise DatasetValidationError("CSV must have a non-empty header row")
        columns = len(header)
        rows = 0
        for row in reader:
            if not row or all(not cell.strip() for cell in row):
                continue
            if len(row) != columns:
                raise DatasetValidationError(
                    "all CSV rows must have the same number of columns as the header"
                )
            rows += 1
    except csv.Error as exc:
        raise DatasetValidationError(f"CSV could not be parsed: {exc}") from exc
    return rows, columns


class DatasetService:
    async def upload(
        self, data: DatasetCreateRequest, *, principal: Principal | None = None
    ) -> DatasetRead:
        settings = get_settings()
        name = _clean_filename(data.filename)
        content = data.content
        if "\x00" in content:
            raise DatasetValidationError("CSV must not contain NUL bytes")
        encoded = content.encode("utf-8")
        max_bytes = settings.analytics_max_upload_mb * 1024 * 1024
        if len(encoded) == 0:
            raise DatasetValidationError("CSV is empty")
        if len(encoded) > max_bytes:
            raise DatasetValidationError(
                f"CSV exceeds the {settings.analytics_max_upload_mb} MB upload limit"
            )
        row_count, _columns = _csv_stats(content)
        dataset_id = uuid4()
        checksum = hashlib.sha256(encoded).hexdigest()
        storage_dir = Path(settings.analytics_upload_dir) / str(data.project_id)
        storage_path = storage_dir / f"{dataset_id}.csv"
        storage_dir.mkdir(parents=True, exist_ok=True)
        storage_path.write_bytes(encoded)

        async with get_session_factory()() as session:
            project = await ProjectRepository(session).get(data.project_id)
            if project is None or not can_access_owned(principal, project.owner_id):
                storage_path.unlink(missing_ok=True)
                raise DatasetNotFoundError(f"project {data.project_id} not found")
            row = await DatasetRepository(session).create(
                dataset_id=dataset_id,
                project_id=project.id,
                name=name,
                size_bytes=len(encoded),
                row_count=row_count,
                checksum=checksum,
                storage_path=str(storage_path),
                uploaded_by=principal.id if principal is not None else None,
            )
            await ResearchRunRepository(session).append_audit(
                None,
                f"user:{principal.id}" if principal is not None else "system",
                "dataset_uploaded",
                {
                    "dataset_id": str(dataset_id),
                    "project_id": str(project.id),
                    "name": name,
                    "size_bytes": len(encoded),
                    "row_count": row_count,
                },
            )
            await session.commit()
            result = DatasetRead.model_validate(row)
        logger.info(
            "dataset uploaded",
            extra=log_extra(
                dataset_id=str(dataset_id),
                project_id=str(data.project_id),
                size_bytes=len(encoded),
                rows=row_count,
            ),
        )
        return result

    async def list_datasets(
        self,
        project_id: UUID,
        *,
        limit: int = 100,
        offset: int = 0,
        principal: Principal | None = None,
    ) -> DatasetList:
        async with get_session_factory()() as session:
            project = await ProjectRepository(session).get(project_id)
            if project is None or not can_access_owned(principal, project.owner_id):
                raise DatasetNotFoundError(f"project {project_id} not found")
            rows, total = await DatasetRepository(session).list_for_project(
                project_id, limit=limit, offset=offset
            )
        return DatasetList(
            items=[DatasetRead.model_validate(row) for row in rows], total=total
        )

    @staticmethod
    async def validate_for_workflow(
        session: object,
        project_id: UUID,
        dataset_ids: list[UUID],
    ) -> list[Dataset]:
        """Load and validate attachments inside the workflow-create transaction."""
        from sqlalchemy.ext.asyncio import AsyncSession

        assert isinstance(session, AsyncSession)
        unique = list(dict.fromkeys(dataset_ids))
        if len(unique) != len(dataset_ids):
            raise DatasetAttachError("dataset_ids must be unique")
        max_datasets = get_settings().analytics_max_datasets_per_workflow
        if len(unique) > max_datasets:
            raise DatasetAttachError(
                f"at most {max_datasets} datasets may be attached to one workflow"
            )
        rows = await DatasetRepository(session).select_for_project(project_id, unique)
        if len(rows) != len(unique):
            raise DatasetAttachError("one or more datasets do not belong to this project")
        attached = [row.name for row in rows if row.workflow_id is not None]
        if attached:
            raise DatasetAttachError(
                "datasets already attached to another workflow: " + ", ".join(attached)
            )
        return rows

    @staticmethod
    async def attach(
        session: object, datasets: list[Dataset], workflow_id: UUID
    ) -> None:
        from sqlalchemy.ext.asyncio import AsyncSession

        assert isinstance(session, AsyncSession)
        repo = DatasetRepository(session)
        for dataset in datasets:
            await repo.attach(dataset, workflow_id)

    @staticmethod
    async def for_workflow(workflow_id: UUID) -> list[dict[str, object]]:
        """Worker-facing references (id/name/path) for a workflow's datasets."""
        async with get_session_factory()() as session:
            rows = await DatasetRepository(session).list_for_workflow(workflow_id)
        return [
            {"id": str(row.id), "name": row.name, "path": row.storage_path}
            for row in rows
        ]
