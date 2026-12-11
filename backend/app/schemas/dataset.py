"""Dataset upload/read schemas (mirrored by the frontend TS types).

Uploads are JSON with a UTF-8 CSV body rather than multipart: it keeps the API
dependency-free and lets the browser validate/read a text file before sending.
The body is capped by ``analytics_max_upload_mb`` in the service.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class DatasetCreateRequest(BaseModel):
    project_id: UUID
    filename: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1)


class DatasetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    workflow_id: UUID | None
    name: str
    content_type: str
    size_bytes: int
    row_count: int | None
    created_at: datetime


class DatasetList(BaseModel):
    items: list[DatasetRead]
    total: int
