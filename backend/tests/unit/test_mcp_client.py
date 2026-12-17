"""MCP client: framing, normalization, retries and configuration."""

from __future__ import annotations

import sys
from typing import Any

import pytest

from app.core.config import Settings
from app.integrations.mcp_client import (
    McpCallResult,
    McpClient,
    McpClientPool,
    McpProtocolError,
    McpServerConfig,
    McpUnavailableError,
    _server_environment,
    load_server_configs,
)


class FakeTransport:
    def __init__(self, responses: dict[str, Any]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, dict[str, Any] | None]] = []
        self.started = False
        self.closed = False

    async def start(self) -> None:
        self.started = True

    async def close(self) -> None:
        self.closed = True

    async def request(self, method: str, params: dict[str, Any] | None = None) -> Any:
        self.calls.append((method, params))
        response = self.responses[method]
        if isinstance(response, Exception):
            raise response
        return response


def _config(name: str = "fake", **kwargs: Any) -> McpServerConfig:
    return McpServerConfig(name=name, command="fake", **kwargs)


async def test_list_tools_normalizes_specs() -> None:
    transport = FakeTransport(
        {
            "tools/list": {
                "tools": [
                    {
                        "name": "search",
                        "description": "Search",
                        "inputSchema": {"type": "object"},
                    },
                    {"description": "no name"},
                ]
            }
        }
    )
    client = McpClient(_config(), transport_factory=lambda _config: transport)

    specs = await client.list_tools()

    assert [(spec.server, spec.name) for spec in specs] == [("fake", "search")]
    assert specs[0].input_schema == {"type": "object"}
    await client.close()
    assert transport.closed


async def test_call_tool_joins_text_and_preserves_errors() -> None:
    transport = FakeTransport(
        {
            "tools/call": {
                "content": [
                    {"type": "text", "text": "one"},
                    {"type": "image", "data": "..."},
                    {"type": "text", "text": "two"},
                ],
                "isError": True,
            }
        }
    )
    client = McpClient(_config(), transport_factory=lambda _config: transport)

    result = await client.call_tool("search", {"query": "x"})

    assert result == McpCallResult(
        ok=False,
        content="one\ntwo",
        is_error=True,
        meta={"structuredContent": None},
    )


async def test_protocol_errors_are_not_retried() -> None:
    transport = FakeTransport({"tools/list": McpProtocolError("bad")})
    client = McpClient(
        _config(max_retries=2), transport_factory=lambda _config: transport
    )

    with pytest.raises(McpProtocolError):
        await client.list_tools()
    assert transport.calls.count(("tools/list", {})) == 1


async def test_transport_failure_restarts_once() -> None:
    failing = FakeTransport({"tools/list": McpUnavailableError("dead")})
    healthy = FakeTransport({"tools/list": {"tools": []}})
    transports = iter([failing, healthy])
    client = McpClient(
        _config(max_retries=1), transport_factory=lambda _config: next(transports)
    )

    assert await client.list_tools() == []
    assert failing.closed
    assert healthy.started


async def test_pool_rejects_unknown_and_disabled_servers() -> None:
    pool = McpClientPool(
        {
            "off": McpServerConfig(name="off", command="fake", enabled=False),
        }
    )
    with pytest.raises(McpUnavailableError):
        await pool.client("missing")
    with pytest.raises(McpUnavailableError):
        await pool.client("off")
    assert pool.server_names == []


def test_load_server_configs_merges_overrides() -> None:
    settings = Settings(
        mcp_enabled=True,
        mcp_servers={
            "web-search": {"enabled": False},
            "custom": {"command": "custom-server", "args": ["--stdio"]},
        },
    )

    configs = load_server_configs(settings)

    assert configs["web-search"].enabled is False
    assert configs["filesystem"].command == sys.executable
    assert configs["custom"].command == "custom-server"
    assert configs["custom"].args == ("--stdio",)


def test_mcp_child_receives_only_runtime_environment_and_explicit_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PATH", "runtime-path")
    monkeypatch.setenv("GROQ_API_KEY", "must-not-inherit")
    monkeypatch.setenv("DATABASE_URL", "must-not-inherit")
    config = McpServerConfig(name="custom", command="server", env={"SERVER_MODE": "safe"})

    child_env = _server_environment(config)

    assert child_env["PATH"] == "runtime-path"
    assert child_env["SERVER_MODE"] == "safe"
    assert "GROQ_API_KEY" not in child_env
    assert "DATABASE_URL" not in child_env


async def test_real_stdio_server_handshake() -> None:
    """The in-repo server works with the active event-loop policy."""
    config = McpServerConfig(
        name="web-search",
        command=sys.executable,
        args=("-m", "app.mcp_servers.web_search"),
        timeout_seconds=20.0,
        max_retries=0,
    )
    client = McpClient(config)
    try:
        specs = await client.list_tools()
        assert [spec.name for spec in specs] == ["search", "fetch"]
        assert await client.health() is True
    finally:
        await client.close()
