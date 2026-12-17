from types import SimpleNamespace

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_agent_catalog_lists_only_registered_backend_agents(
    authenticated_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = SimpleNamespace(
        names=lambda: ["project_manager", "qa_engineer"],
        get=lambda name: SimpleNamespace(model=f"model-for-{name}"),
    )
    monkeypatch.setattr("app.api.agents.get_agent_registry", lambda: registry)

    response = await authenticated_client.get("/api/agents")

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "name": "project_manager",
                "model": "model-for-project_manager",
                "status": "registered",
            },
            {
                "name": "qa_engineer",
                "model": "model-for-qa_engineer",
                "status": "registered",
            },
        ]
    }
