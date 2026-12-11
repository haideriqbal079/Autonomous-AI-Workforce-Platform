"""Unit tests: agent registry startup behavior + research endpoint degradation.

Regression guard: a missing LLM provider key must NOT crash API startup and
must surface as a per-request 503 on agent endpoints (not a crash, not a 500).
"""

import asyncio
from unittest.mock import patch

import pytest
from httpx import AsyncClient

from app.agents.shared import registry as registry_module
from app.core.config import get_settings
from app.integrations import llm_gateway
from app.schemas.research import ResearchRequest
from app.services.research import ResearchService


@pytest.fixture
def no_gateway_config():
    """Point settings at a provider with no API key; reset module state after."""
    settings = get_settings()
    original = (settings.groq_api_key, settings.llm_provider)
    settings.groq_api_key = None
    settings.llm_provider = "groq"
    registry_module._registry = None
    llm_gateway.get_llm_gateway.cache_clear()
    yield
    settings.groq_api_key, settings.llm_provider = original
    registry_module._registry = None
    llm_gateway.get_llm_gateway.cache_clear()


def test_init_agents_survives_missing_api_key(no_gateway_config) -> None:
    reg = registry_module.init_agents()
    assert reg.names() == []  # empty registry, no exception


async def test_research_endpoint_returns_503_without_gateway(
    authenticated_client: AsyncClient, no_gateway_config
) -> None:
    resp = await authenticated_client.post(
        "/api/research",
        json={"project_id": "00000000-0000-0000-0000-000000000001", "question": "what is this?"},
    )
    assert resp.status_code == 503
    assert "not configured" in resp.json()["detail"]


async def test_research_endpoint_requires_authentication(
    client: AsyncClient, no_gateway_config
) -> None:
    resp = await client.post(
        "/api/research",
        json={"project_id": "00000000-0000-0000-0000-000000000001", "question": "what is this?"},
    )
    assert resp.status_code == 401


def test_init_agents_builds_agents_with_valid_config() -> None:
    """With a key present, the registry contains the research agent."""
    settings = get_settings()
    original = settings.groq_api_key
    settings.groq_api_key = "test-key-not-a-real-secret"
    registry_module._registry = None
    llm_gateway.get_llm_gateway.cache_clear()
    try:
        reg = registry_module.init_agents()
        assert reg.names() == [
            "code_reviewer",
            "data_analyst",
            "project_manager",
            "qa_engineer",
            "research_analyst",
            "software_engineer",
        ]
    finally:
        settings.groq_api_key = original
        registry_module._registry = None
        llm_gateway.get_llm_gateway.cache_clear()


def test_research_fails_fast_before_db_writes(no_gateway_config) -> None:
    """No orphan run chain is created when the gateway is unconfigured."""
    with patch("app.services.research.get_session_factory") as factory:
        request = ResearchRequest(
            project_id="00000000-0000-0000-0000-000000000001", question="stub question"
        )
        with pytest.raises(registry_module.UnknownAgentError):
            asyncio.run(ResearchService().run_research(request))
        factory.assert_not_called()
