"""Artifact version diff: unified output, truncation and sibling selection."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.db.models import Artifact, TaskArtifact
from app.services.artifact_diff import (
    artifact_text,
    build_artifact_diff,
    unified_diff,
)


class FakeScalars:
    def __init__(self, items: list[Any]) -> None:
        self._items = items

    def __iter__(self) -> Any:
        return iter(self._items)

    def first(self) -> Any:
        return self._items[0] if self._items else None


class FakeResult:
    def __init__(self, items: list[Any]) -> None:
        self._items = items

    def scalars(self) -> FakeScalars:
        return FakeScalars(self._items)


class FakeSession:
    def __init__(self, artifact: Artifact, responses: list[list[Any]]) -> None:
        self._artifact = artifact
        self._responses = responses

    async def get(self, _model: Any, artifact_id: Any) -> Artifact | None:
        return self._artifact if artifact_id == self._artifact.id else None

    async def execute(self, _statement: Any) -> FakeResult:
        return FakeResult(self._responses.pop(0))


def _artifact(tmp_path: Path, name: str, version: int, payload: str) -> Artifact:
    path = tmp_path / f"v{version}" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return Artifact(
        id=uuid4(),
        workflow_id=uuid4(),
        kind="code_file",
        path=str(path),
        summary="",
        version=version,
        created_by_agent="software_engineer",
    )


def test_unified_diff_reports_changes_and_truncates() -> None:
    diff, truncated = unified_diff("a\nb", "a\nc", fromfile="old", tofile="new")

    assert "-b" in diff and "+c" in diff
    assert truncated is False

    many, truncated = unified_diff(
        "\n".join(str(i) for i in range(20)),
        "\n".join(str(i + 1) for i in range(20)),
        fromfile="old",
        tofile="new",
        max_lines=3,
    )
    assert len(many.splitlines()) == 3
    assert truncated is True


def test_artifact_text_renders_structured_payloads() -> None:
    assert artifact_text("code") == "code"
    assert artifact_text({"b": 1, "a": 2}) == '{\n  "a": 2,\n  "b": 1\n}'


async def test_build_artifact_diff_uses_same_task_and_file_name(tmp_path: Path) -> None:
    previous = _artifact(tmp_path, "main.py", 1, "print('old')")
    current = _artifact(tmp_path, "main.py", 2, "print('new')")
    current.workflow_id = previous.workflow_id
    link = TaskArtifact(
        id=uuid4(),
        task_id=uuid4(),
        artifact_id=current.id,
        role="output",
    )
    session = FakeSession(current, [[link], [previous]])

    result = await build_artifact_diff(session, current.workflow_id, current.id)  # type: ignore[arg-type]

    assert result is not None
    assert result.previous is not None
    assert result.previous.version == 1
    assert "-print('old')" in result.diff
    assert "+print('new')" in result.diff
    assert result.unavailable_reason is None


async def test_build_artifact_diff_reports_missing_previous(tmp_path: Path) -> None:
    current = _artifact(tmp_path, "main.py", 1, "print('new')")
    session = FakeSession(current, [[], []])

    result = await build_artifact_diff(session, current.workflow_id, current.id)  # type: ignore[arg-type]

    assert result is not None
    assert result.previous is None
    assert result.unavailable_reason == "no previous version of this artifact"


async def test_build_artifact_diff_rejects_other_workflow(tmp_path: Path) -> None:
    current = _artifact(tmp_path, "main.py", 1, "x")
    session = FakeSession(current, [])

    result = await build_artifact_diff(session, uuid4(), current.id)  # type: ignore[arg-type]

    assert result is None
