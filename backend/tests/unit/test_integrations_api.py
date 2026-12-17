"""The MCP inventory endpoint reports configured servers and tool policy."""

import asyncio

import pytest

from app.api.integrations import mcp_inventory
from app.core.config import get_settings


class _PoliciesResult:
    def scalars(self):
        return iter(())


class _Session:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def execute(self, _statement):
        return _PoliciesResult()


def _install_empty_policy_session(monkeypatch) -> None:
    from app.api import integrations

    monkeypatch.setattr(integrations, "get_session_factory", lambda: lambda: _Session())


@pytest.fixture(autouse=True)
def clear_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_mcp_inventory_reports_default_configured_servers(monkeypatch) -> None:
    _install_empty_policy_session(monkeypatch)
    monkeypatch.setenv("MCP_ENABLED", "true")
    monkeypatch.delenv("MCP_SERVERS", raising=False)

    result = asyncio.run(mcp_inventory(None))

    assert result["enabled"] is True
    assert [row["name"] for row in result["servers"]] == [
        "db-readonly",
        "filesystem",
        "web-search",
    ]
    assert all(row["status"] == "configured" for row in result["servers"])


def test_mcp_inventory_reports_disabled_configuration(monkeypatch) -> None:
    monkeypatch.setenv("MCP_ENABLED", "false")

    result = asyncio.run(mcp_inventory(None))

    assert result == {"enabled": False, "servers": []}
