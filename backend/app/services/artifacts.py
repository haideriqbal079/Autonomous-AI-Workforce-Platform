"""Artifact store: files on disk, rows in Postgres (written by reference only).

Phase 1 keeps artifacts on the local filesystem under ``artifacts_dir``;
Phase 5 moves storage to an object store behind this same module boundary.
"""

from __future__ import annotations

import json
from pathlib import Path
from uuid import UUID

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
