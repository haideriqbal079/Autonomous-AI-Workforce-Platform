"""In-repo MCP servers: scope enforcement, framing and response parsing."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.mcp_servers import _stdio, filesystem, web_search
from app.mcp_servers._stdio import ServerSpec, ServerTool


def test_filesystem_read_write_list_are_scoped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MCP_FILESYSTEM_ROOT", str(tmp_path))

    written = filesystem.write_file({"path": "notes/todo.txt", "content": "hello"})
    read = filesystem.read_file({"path": "notes/todo.txt"})
    listed = filesystem.list_dir({"path": "notes"})

    assert written == {"path": "notes/todo.txt", "bytes": 5, "created": True}
    assert read["content"] == "hello" and read["truncated"] is False
    assert listed["entries"] == [{"name": "todo.txt", "type": "file", "size": 5}]


@pytest.mark.parametrize("path", ["../escape.txt", "C:/Windows/win.ini", "/etc/passwd", "~/x"])
def test_filesystem_rejects_paths_outside_root(
    path: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MCP_FILESYSTEM_ROOT", str(tmp_path))
    with pytest.raises(ValueError):
        filesystem.read_file({"path": path})


def test_filesystem_caps_writes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MCP_FILESYSTEM_ROOT", str(tmp_path))
    with pytest.raises(ValueError):
        filesystem.write_file(
            {"path": "big.txt", "content": "x" * (filesystem.MAX_WRITE_BYTES + 1)}
        )


def test_filesystem_read_is_truncated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MCP_FILESYSTEM_ROOT", str(tmp_path))
    (tmp_path / "data.txt").write_text("abcdef", encoding="utf-8")

    result = filesystem.read_file({"path": "data.txt", "max_bytes": 3})

    assert result["content"] == "abc"
    assert result["truncated"] is True
    assert result["bytes"] == 6


def test_web_search_parses_and_sanitizes_snippets() -> None:
    payload = {
        "query": {
            "search": [
                {
                    "title": "Example page",
                    "snippet": '<span class="searchmatch">Example</span> &amp; more',
                },
                {"title": "", "snippet": "ignored"},
            ]
        }
    }

    result = web_search._parse_search_payload(payload, "example")

    assert result["query"] == "example"
    assert result["results"] == [
        {
            "title": "Example page",
            "snippet": "Example & more",
            "url": "https://en.wikipedia.org/wiki/Example_page",
        }
    ]


def _spec(handler: Any) -> ServerSpec:
    return ServerSpec(
        name="test",
        version="0",
        tools=(
            ServerTool(
                name="boom",
                description="",
                input_schema={"type": "object"},
                handler=handler,
            ),
        ),
    )


def test_dispatch_initialize_and_tools_list() -> None:
    spec = _spec(lambda args: args)

    initialized = _stdio._dispatch(
        spec, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
    )
    listed = _stdio._dispatch(
        spec, {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}
    )

    assert initialized is not None
    assert initialized["result"]["serverInfo"]["name"] == "test"
    assert listed is not None
    assert listed["result"]["tools"][0]["name"] == "boom"


def test_dispatch_tool_failure_is_a_tool_result_not_a_protocol_error() -> None:
    def fail(_args: dict[str, Any]) -> Any:
        raise ValueError("bad input")

    response = _stdio._dispatch(
        _spec(fail),
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {"name": "boom", "arguments": {}},
        },
    )

    assert response is not None
    assert response["id"] == 7
    assert response["result"]["isError"] is True
    assert response["result"]["content"][0]["text"] == "bad input"


def test_notifications_get_no_response() -> None:
    assert (
        _stdio._dispatch(
            _spec(lambda args: args),
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
        )
        is None
    )
