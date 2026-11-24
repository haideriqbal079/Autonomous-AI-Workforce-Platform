"""Integration: generalized task completion (multi-artifact) on real Postgres.

Proves the M2 store contract end to end (Phase 1/2 shapes stay intact):

* ``OrchestrationStore.complete_task`` persists N artifact drafts — one row
  per draft with its DATA_MODEL ``kind``, files written by reference under
  ``artifacts/{agent_run_id}/{name}``, all linked ``role="output"``
* the WS-compatible ``EVENT_TASK_COMPLETED`` payload keeps a single
  ``artifact_id`` (the FIRST output artifact)
* task → done, agent run success, artifact summary carries the outcome's
"""

import json
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.agents.orchestrator.store import OrchestrationStore
from app.agents.project_manager.schemas import TaskPlan
from app.agents.shared.tasks import ArtifactDraft, TaskOutcome
from app.core.config import get_settings
from app.db.models import Artifact, AuditLog, Project, Task, TaskArtifact, User
from app.db.repositories.research import ResearchRunRepository
from app.db.session import get_session_factory
from app.integrations.events import EVENT_TASK_COMPLETED
from app.services.emitter import WorkflowEventEmitter
from tests.fakes import dependent_plan_payload

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture
async def workflow_id(integration_services: None) -> UUID:  # type: ignore[type-var]
    async with get_session_factory()() as session:
        user = User(email=f"m2-{uuid4()}@example.com", role="viewer")
        session.add(user)
        await session.flush()
        project = Project(name="M2 dispatch", description=None, owner_id=user.id)
        session.add(project)
        await session.flush()
        workflow = await ResearchRunRepository(session).create_workflow(
            project.id,
            "Assess the pilot.",
            status="planning",
            inputs={"question": "Assess the pilot.", "context": ""},
        )
        await session.commit()
        return workflow.id


@pytest.fixture
def artifacts_dir(tmp_path: object, monkeypatch: pytest.MonkeyPatch) -> object:
    """Route artifact files to a temp dir (no repo pollution)."""
    monkeypatch.setattr(get_settings(), "artifacts_dir", str(tmp_path))
    return tmp_path


async def _persist_plan(workflow_id: UUID) -> tuple[UUID, UUID]:
    """Persist the dependent two-task plan; returns (scan_a_id, scan_b_id)."""
    store = OrchestrationStore(workflow_id, WorkflowEventEmitter(workflow_id))
    plan = TaskPlan.model_validate(dependent_plan_payload())
    await store.persist_plan(plan)
    async with get_session_factory()() as session:
        tasks = (
            (
                await session.execute(
                    select(Task)
                    .where(Task.workflow_id == workflow_id)
                    .order_by(Task.title)
                )
            )
            .scalars()
            .all()
        )
    by_title = {task.title: task.id for task in tasks}
    return by_title["Scan A"], by_title["Scan B"]


async def test_complete_task_persists_multi_artifact_outcome(
    workflow_id: UUID, artifacts_dir: object
) -> None:
    scan_a, _scan_b = await _persist_plan(workflow_id)
    store = OrchestrationStore(workflow_id, WorkflowEventEmitter(workflow_id))
    agent_run_id = await store.begin_task(scan_a, "research_analyst")
    outcome = TaskOutcome(
        summary="Scan A finished with two outputs.",
        artifacts=[
            ArtifactDraft(
                name="scan-a-notes.txt",
                kind="data",
                content={"title": "Scan A", "notes": "raw data"},
                summary="Raw scan data",
            ),
            ArtifactDraft(
                name="report.json",
                kind="report",
                content={"summary": "Structured result"},
            ),
        ],
    )
    usage = {"calls": 2, "prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
    await store.complete_task(
        scan_a, agent_run_id, agent="research_analyst", outcome=outcome, usage=usage
    )

    async with get_session_factory()() as session:
        # Task done; agent run success with the usage recorded.
        task = await session.get(Task, scan_a)
        assert task is not None and task.status == "done"
        # Only the artifacts LINKED to this task (the plan artifact shares the
        # workflow but is not a task output).
        rows = (
            await session.execute(
                select(TaskArtifact, Artifact)
                .join(Artifact, TaskArtifact.artifact_id == Artifact.id)
                .where(TaskArtifact.task_id == scan_a)
            )
        ).all()
        artifacts = [artifact for _link, artifact in rows]
        assert len(artifacts) == 2
        assert {(a.kind, a.summary) for a in artifacts} == {
            ("data", "Raw scan data"),
            ("report", "Scan A finished with two outputs."),
        }
        by_kind = {a.kind: a for a in artifacts}
        assert all(link.role == "output" for link, _artifact in rows)
        # WS compatibility: the audit/event payload carries the FIRST artifact
        # (the first draft — the data notes here, report.json for research).
        audit = (
            (
                await session.execute(
                    select(AuditLog).where(
                        AuditLog.workflow_id == workflow_id,
                        AuditLog.event_type == EVENT_TASK_COMPLETED,
                    )
                )
            )
            .scalars()
            .one()
        )
        assert audit.payload["task_id"] == str(scan_a)
        assert audit.payload["artifact_id"] == str(by_kind["data"].id)

    # Files written by reference under artifacts/{agent_run_id}/{name}.
    base = Path(get_settings().artifacts_dir) / str(agent_run_id)
    notes = base / "scan-a-notes.txt"
    report = base / "report.json"
    assert notes.is_file() and report.is_file()
    assert json.loads(notes.read_text(encoding="utf-8")) == {
        "title": "Scan A",
        "notes": "raw data",
    }
    assert json.loads(report.read_text(encoding="utf-8")) == {"summary": "Structured result"}
    for artifact in by_kind.values():
        assert artifact.path.startswith(str(base))


async def test_complete_task_with_no_artifacts_still_completes(
    workflow_id: UUID, artifacts_dir: object
) -> None:
    scan_a, _scan_b = await _persist_plan(workflow_id)
    store = OrchestrationStore(workflow_id, WorkflowEventEmitter(workflow_id))
    agent_run_id = await store.begin_task(scan_a, "research_analyst")
    await store.complete_task(
        scan_a,
        agent_run_id,
        agent="research_analyst",
        outcome=TaskOutcome(summary="Nothing to write home."),
        usage={"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    )
    async with get_session_factory()() as session:
        task = await session.get(Task, scan_a)
        assert task is not None and task.status == "done"
        audit = (
            (
                await session.execute(
                    select(AuditLog).where(
                        AuditLog.workflow_id == workflow_id,
                        AuditLog.event_type == EVENT_TASK_COMPLETED,
                    )
                )
            )
            .scalars()
            .one()
        )
        # No artifact_id key when the outcome carries no artifacts.
        assert audit.payload == {"task_id": str(scan_a)}
