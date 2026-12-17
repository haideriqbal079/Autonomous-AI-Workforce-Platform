"""Integration tests: real Postgres + Redis via testcontainers, real migrations.

These validate what unit tests cannot: the Alembic migration actually creates
the documented schema, and the API talks to both services correctly.
"""

import pytest
from httpx import AsyncClient
from sqlalchemy import text

from app.db.session import get_session_factory

pytestmark = pytest.mark.integration


@pytest.fixture
async def migrated_client(integration_admin_client: AsyncClient) -> AsyncClient:
    return integration_admin_client


async def test_migrations_create_all_documented_tables(migrated_client: AsyncClient) -> None:
    expected = {
        "users",
        "projects",
        "workflows",
        "tasks",
        "artifacts",
        "task_artifacts",
        "agent_runs",
        "llm_calls",
        "tool_calls",
        "approvals",
        "audit_log",
        "mcp_tools",
        "datasets",
        "alembic_version",
    }
    async with get_session_factory()() as session:
        rows = await session.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        )
        tables = {r[0] for r in rows}
    assert expected <= tables


async def test_readiness_requires_an_active_worker(migrated_client: AsyncClient) -> None:
    resp = await migrated_client.get("/api/health/ready")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "degraded"
    assert body["checks"]["postgres"]["ok"] is True
    assert body["checks"]["redis"]["ok"] is True
    assert body["checks"]["worker"]["ok"] is False


async def test_project_create_and_list_roundtrip(migrated_client: AsyncClient) -> None:
    created = await migrated_client.post(
        "/api/projects", json={"name": "Demo", "description": "first project"}
    )
    assert created.status_code == 201
    body = created.json()
    assert body["name"] == "Demo"
    project_id = body["id"]

    listed = await migrated_client.get("/api/projects")
    assert listed.status_code == 200
    items = listed.json()
    # Data persists across integration tests in the shared container; assert on
    # the created row rather than a global count.
    assert any(item["id"] == project_id for item in items["items"])
    assert items["total"] >= 1


async def test_project_validation_rejects_empty_name(migrated_client: AsyncClient) -> None:
    resp = await migrated_client.post("/api/projects", json={"name": ""})
    assert resp.status_code == 422


async def test_liveness_does_not_touch_dependencies(migrated_client: AsyncClient) -> None:
    resp = await migrated_client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


async def test_create_workflow_without_datasets(migrated_client: AsyncClient) -> None:
    """Datasets are optional: research can start with an empty dataset list."""
    client = migrated_client
    project = await client.post(
        "/api/projects", json={"name": "Calculator_AI", "description": "No datasets yet"}
    )
    assert project.status_code == 201, project.text
    project_id = project.json()["id"]

    created = await client.post(
        "/api/workflows",
        json={
            "project_id": project_id,
            "goal": "Assess the pilot program for expansion.",
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["status"] == "planning"
    assert body["workflow_id"]

    detail = await client.get(f"/api/workflows/{body['workflow_id']}")
    assert detail.status_code == 200
    assert detail.json()["datasets"] == []
