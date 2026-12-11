"""Phase 4 integration: datasets, cost rollups, audit browsing and traces.

Runs against real Postgres/Redis with real migrations (skips without Docker).
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from httpx import AsyncClient

from app.core.tracing import trace_id_for_workflow
from app.db.models import AuditLog, LlmCall
from app.db.session import get_session_factory

pytestmark = pytest.mark.integration


@pytest.fixture
async def upload_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "analytics_upload_dir", str(tmp_path))
    return tmp_path


async def _project(client: AsyncClient, name: str = "Analytics project") -> str:
    response = await client.post("/api/projects", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def _upload(client: AsyncClient, project_id: str, name: str = "sales.csv") -> dict:
    response = await client.post(
        "/api/datasets",
        json={
            "project_id": project_id,
            "filename": name,
            "content": "region,revenue\nnorth,30\nsouth,10\n",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _workflow(client: AsyncClient, project_id: str, dataset_ids: list[str]) -> dict:
    response = await client.post(
        "/api/workflows",
        json={
            "project_id": project_id,
            "goal": "Analyse revenue by region and report the leading region.",
            "dataset_ids": dataset_ids,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


class TestDatasets:
    async def test_upload_list_and_attach_roundtrip(
        self, integration_admin_client: AsyncClient, upload_dir: Path
    ) -> None:
        client = integration_admin_client
        project_id = await _project(client, "Dataset roundtrip")
        dataset = await _upload(client, project_id)

        assert dataset["project_id"] == project_id
        assert dataset["workflow_id"] is None
        assert dataset["name"] == "sales.csv"
        assert dataset["row_count"] == 2
        assert dataset["content_type"] == "text/csv"
        # Bytes are stored under an id-derived name, not the submitted name.
        stored = sorted(upload_dir.rglob("*.csv"))  # noqa: ASYNC240 — test-only I/O
        assert len(stored) == 1 and stored[0].name == f"{dataset['id']}.csv"

        listed = await client.get("/api/datasets", params={"project_id": project_id})
        assert listed.status_code == 200
        assert [item["id"] for item in listed.json()["items"]] == [dataset["id"]]

        created = await _workflow(client, project_id, [dataset["id"]])
        detail = await client.get(f"/api/workflows/{created['workflow_id']}")
        assert detail.status_code == 200
        body = detail.json()
        assert [item["id"] for item in body["datasets"]] == [dataset["id"]]
        assert body["datasets"][0]["workflow_id"] == created["workflow_id"]
        assert body["trace_id"] == trace_id_for_workflow(created["workflow_id"])

        # A dataset is attached to exactly one workflow.
        second = await client.post(
            "/api/workflows",
            json={
                "project_id": project_id,
                "goal": "Reuse the same dataset for a second analysis run.",
                "dataset_ids": [dataset["id"]],
            },
        )
        assert second.status_code == 422
        assert "already attached" in second.json()["detail"]

    async def test_upload_validation_rejects_non_csv(
        self, integration_admin_client: AsyncClient, upload_dir: Path
    ) -> None:
        client = integration_admin_client
        project_id = await _project(client, "Bad upload")
        response = await client.post(
            "/api/datasets",
            json={"project_id": project_id, "filename": "data.json", "content": "{}"},
        )
        assert response.status_code == 422
        assert "CSV" in response.json()["detail"]

    async def test_upload_to_unknown_project_is_404(
        self, integration_admin_client: AsyncClient, upload_dir: Path
    ) -> None:
        response = await integration_admin_client.post(
            "/api/datasets",
            json={
                "project_id": str(uuid4()),
                "filename": "sales.csv",
                "content": "a,b\n1,2\n",
            },
        )
        assert response.status_code == 404
        # The file written before the ownership check is removed again.
        assert list(upload_dir.rglob("*.csv")) == []  # noqa: ASYNC240 — test-only I/O


class TestObservability:
    async def test_costs_audit_and_trace_for_one_workflow(
        self, integration_admin_client: AsyncClient, upload_dir: Path
    ) -> None:
        client = integration_admin_client
        project_id = await _project(client, "Observability")
        created = await _workflow(client, project_id, [])
        workflow_id = created["workflow_id"]
        trace_id = trace_id_for_workflow(workflow_id)

        async with get_session_factory()() as session:
            session.add_all(
                [
                    LlmCall(
                        workflow_id=workflow_id,
                        provider="groq",
                        model="openai/gpt-oss-120b",
                        prompt_tokens=1_000_000,
                        completion_tokens=500_000,
                        cost_usd=Decimal("0.450000"),
                        latency_ms=120,
                        status="success",
                        trace_id=trace_id,
                        span_id="a" * 16,
                    ),
                    LlmCall(
                        workflow_id=workflow_id,
                        provider="groq",
                        model="unpriced/model",
                        prompt_tokens=100,
                        completion_tokens=50,
                        cost_usd=None,
                        latency_ms=80,
                        status="success",
                        trace_id=trace_id,
                        span_id="b" * 16,
                    ),
                    LlmCall(
                        workflow_id=workflow_id,
                        provider="groq",
                        model="openai/gpt-oss-120b",
                        prompt_tokens=0,
                        completion_tokens=0,
                        cost_usd=None,
                        latency_ms=5,
                        status="error",
                        error="rate limited",
                        trace_id=trace_id,
                        span_id="c" * 16,
                    ),
                    AuditLog(
                        workflow_id=workflow_id,
                        actor="agent:project_manager",
                        event_type="plan_created",
                        payload={"revision": 1},
                        trace_id=trace_id,
                    ),
                ]
            )
            await session.commit()

        costs = await client.get("/api/costs", params={"workflow_id": workflow_id})
        assert costs.status_code == 200, costs.text
        summary = costs.json()
        assert summary["scope"] == "workflow"
        assert summary["workflow_id"] == workflow_id
        # Successful calls only: the failed call is not billed or counted.
        assert summary["calls"] == 2
        assert summary["prompt_tokens"] == 1_000_100
        assert summary["completion_tokens"] == 500_050
        assert summary["total_tokens"] == 1_500_150
        assert summary["cost_usd"] == pytest.approx(0.45)
        assert summary["unpriced_calls"] == 1
        assert {bucket["key"]: bucket for bucket in summary["by_model"]}[
            "unpriced/model"
        ]["unpriced_calls"] == 1

        workspace = await client.get("/api/costs")
        assert workspace.status_code == 200
        assert workspace.json()["scope"] == "workspace"
        assert any(
            bucket["key"] == workflow_id for bucket in workspace.json()["by_workflow"]
        )

        audit = await client.get("/api/audit", params={"workflow_id": workflow_id})
        assert audit.status_code == 200
        events = audit.json()["items"]
        assert any(
            event["event_type"] == "plan_created" and event["trace_id"] == trace_id
            for event in events
        )

        trace = await client.get(f"/api/workflows/{workflow_id}/trace")
        assert trace.status_code == 200
        body = trace.json()
        assert body["trace_id"] == trace_id
        assert len(body["llm_calls"]) == 3
        assert any(event["event_type"] == "plan_created" for event in body["audit_events"])

    async def test_cost_for_unknown_workflow_is_404(
        self, integration_admin_client: AsyncClient
    ) -> None:
        response = await integration_admin_client.get(
            "/api/costs", params={"workflow_id": str(uuid4())}
        )
        assert response.status_code == 404
        trace = await integration_admin_client.get(
            f"/api/workflows/{uuid4()}/trace"
        )
        assert trace.status_code == 404
