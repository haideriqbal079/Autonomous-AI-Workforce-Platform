"""Artifact version diff: what changed between two attempts of the same task.

Artifacts are versioned by the producing task's attempt
(``docs/DATA_MODEL.md``), and the file name is stable across attempts
(``artifacts/{run_id}/{name}``). "Previous version" therefore means: same
producing task, same file name, lower version. Plan/final-report artifacts have
no task link and fall back to same-path history within the workflow.

The diff is computed in the API process from stored JSON payloads; payloads are
size-capped before reading so a huge artifact degrades to an explicit
"unavailable" response instead of exhausting memory.
"""

from __future__ import annotations

import difflib
import json
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Artifact, TaskArtifact
from app.schemas.workflow import ArtifactDiffResponse, ArtifactVersionRead
from app.services.artifacts import read_artifact_content

MAX_DIFF_BYTES = 400_000
MAX_DIFF_LINES = 4_000


def artifact_text(content: object) -> str | None:
    """Render a stored payload as text for diffing."""
    if content is None:
        return None
    if isinstance(content, str):
        return content
    try:
        return json.dumps(content, ensure_ascii=False, indent=2, sort_keys=True)
    except (TypeError, ValueError):
        return str(content)


def unified_diff(
    old: str,
    new: str,
    *,
    fromfile: str,
    tofile: str,
    max_lines: int = MAX_DIFF_LINES,
) -> tuple[str, bool]:
    """Unified diff with a hard line cap (the tail is reported as truncated)."""
    lines = list(
        difflib.unified_diff(
            old.splitlines(),
            new.splitlines(),
            fromfile=fromfile,
            tofile=tofile,
            lineterm="",
        )
    )
    truncated = len(lines) > max_lines
    return "\n".join(lines[:max_lines]), truncated


async def build_artifact_diff(
    session: AsyncSession, workflow_id: UUID, artifact_id: UUID
) -> ArtifactDiffResponse | None:
    artifact = await session.get(Artifact, artifact_id)
    if artifact is None or artifact.workflow_id != workflow_id:
        return None
    previous = await _previous_version(session, artifact)
    current_read = _version_read(artifact)
    if previous is None:
        return ArtifactDiffResponse(
            artifact=current_read,
            previous=None,
            diff="",
            truncated=False,
            unavailable_reason="no previous version of this artifact",
        )

    current_content = read_artifact_content(
        artifact.path, max_bytes=MAX_DIFF_BYTES
    )
    previous_content = read_artifact_content(
        previous.path, max_bytes=MAX_DIFF_BYTES
    )
    if current_content is None or previous_content is None:
        return ArtifactDiffResponse(
            artifact=current_read,
            previous=_version_read(previous),
            diff="",
            truncated=False,
            unavailable_reason="artifact payload is too large or unreadable",
        )
    diff, truncated = unified_diff(
        artifact_text(previous_content) or "",
        artifact_text(current_content) or "",
        fromfile=f"{Path(previous.path).name} (v{previous.version})",
        tofile=f"{Path(artifact.path).name} (v{artifact.version})",
    )
    return ArtifactDiffResponse(
        artifact=current_read,
        previous=_version_read(previous),
        diff=diff,
        truncated=truncated,
        unavailable_reason=None,
    )


async def _previous_version(session: AsyncSession, artifact: Artifact) -> Artifact | None:
    link = (
        await session.execute(
            select(TaskArtifact).where(
                TaskArtifact.artifact_id == artifact.id,
                TaskArtifact.role == "output",
            )
        )
    ).scalars().first()
    name = Path(artifact.path).name
    if link is not None:
        rows = (
            await session.execute(
                select(Artifact)
                .join(TaskArtifact, TaskArtifact.artifact_id == Artifact.id)
                .where(
                    TaskArtifact.task_id == link.task_id,
                    TaskArtifact.role == "output",
                    Artifact.version < artifact.version,
                )
                .order_by(Artifact.version.desc(), Artifact.created_at.desc())
            )
        ).scalars()
        for candidate in rows:
            if Path(candidate.path).name == name:
                return candidate
        return None
    rows = (
        await session.execute(
            select(Artifact)
            .where(
                Artifact.workflow_id == artifact.workflow_id,
                Artifact.version < artifact.version,
            )
            .order_by(Artifact.version.desc(), Artifact.created_at.desc())
        )
    ).scalars()
    for candidate in rows:
        if Path(candidate.path).name == name:
            return candidate
    return None


def _version_read(artifact: Artifact) -> ArtifactVersionRead:
    return ArtifactVersionRead(
        id=artifact.id,
        version=artifact.version,
        kind=artifact.kind,
        path=artifact.path,
        summary=artifact.summary,
        created_by_agent=artifact.created_by_agent,
    )
