"""Artifact store: files on disk, rows in Postgres (written by reference only).

Phase 1 keeps artifacts on the local filesystem under ``artifacts_dir``;
Phase 5 moves storage to an object store behind this same module boundary.
"""

from __future__ import annotations

import json
from pathlib import Path
from uuid import UUID

from app.agents.project_manager.schemas import TaskPlan
from app.agents.research_analyst.schemas import ResearchReport
from app.core.config import get_settings


def write_report_file(run_id: UUID, report: ResearchReport) -> str:
    """Persist a validated report as JSON; returns the by-reference path."""
    artifacts_dir = Path(get_settings().artifacts_dir) / str(run_id)
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    path = artifacts_dir / "report.json"
    path.write_text(
        json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return str(path)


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
