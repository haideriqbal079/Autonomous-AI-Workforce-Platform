"""Artifact store: files on disk, rows in Postgres (written by reference only).

Phase 1 keeps artifacts on the local filesystem under ``artifacts_dir``;
Phase 5 moves storage to an object store behind this same module boundary.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from uuid import UUID

from app.agents.project_manager.schemas import TaskPlan
from app.agents.research_analyst.schemas import ResearchReport
from app.agents.shared.tasks import ArtifactDraft
from app.core.config import get_settings


def write_report_file(run_id: UUID, report: ResearchReport) -> str:
    """Persist a validated report as JSON; returns the by-reference path.

    (Phase 1 standalone research service path; the orchestrator's generalized
    dispatch uses :func:`write_artifact_drafts`.)"""
    artifacts_dir = Path(get_settings().artifacts_dir) / str(run_id)
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    path = artifacts_dir / "report.json"
    path.write_text(
        json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return str(path)


def write_artifact_drafts(run_id: UUID, drafts: Sequence[ArtifactDraft]) -> list[str]:
    """Persist each outcome draft as ``artifacts/{run_id}/{name}``; returns the
    by-reference paths in draft order.

    Generic writer for the generalized task dispatch: the Research Analyst's
    single ``report.json`` draft produces the exact Phase 1/2 path."""
    return [_write_json(run_id, draft.name, draft.content) for draft in drafts]


def read_artifact_content(path: str, *, max_bytes: int | None = None) -> object | None:
    """Load a persisted artifact's JSON payload (``None`` when unreadable).

    Artifact files are written as JSON by :func:`_write_json`, so a
    ``code_file`` artifact reads back as the code string it was persisted from.
    ``max_bytes`` refuses oversized files *before* reading them, so a large
    artifact is passed by reference only instead of being loaded into memory.
    """
    try:
        if max_bytes is not None and Path(path).stat().st_size > max_bytes:
            return None
        loaded: object = json.loads(Path(path).read_text(encoding="utf-8"))
        return loaded
    except (OSError, ValueError):
        return None


def write_plan_file(workflow_id: UUID, plan: TaskPlan, revision: int) -> str:
    """Persist the PM's task DAG (the plan artifact is the plan's source of
    truth: task rows are its execution projection)."""
    return _write_json(
        workflow_id,
        f"plan_v{revision}.json",
        {"revision": revision, **plan.model_dump(mode="json")},
    )


def write_final_report_file(workflow_id: UUID, report: dict[str, object]) -> str:
    """Persist the aggregated workflow report (finish or failure report)."""
    return _write_json(workflow_id, "final_report.json", report)


def _write_json(workflow_id: UUID, name: str, payload: object) -> str:
    artifacts_dir = Path(get_settings().artifacts_dir) / str(workflow_id)
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    path = artifacts_dir / name
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    return str(path)
