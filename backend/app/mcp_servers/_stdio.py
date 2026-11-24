"""Minimal MCP stdio server loop (JSON-RPC 2.0, newline-delimited).

Deliberately dependency-free and synchronous: an MCP server is a short-lived
child process, and a blocking read loop is the simplest correct framing. Tool
failures are returned as MCP tool results (``isError: true``) — never as
protocol errors — so the client can show "the tool failed" without treating it
as a broken connection.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

PROTOCOL_VERSION = "2024-11-05"

ToolHandler = Callable[[dict[str, Any]], Any]


@dataclass(frozen=True)
class ServerTool:
    name: str
    description: str
    input_schema: dict[str, Any]
    handler: ToolHandler = field(compare=False, repr=False)


@dataclass(frozen=True)
class ServerSpec:
    name: str
    version: str
    tools: tuple[ServerTool, ...]

    def tool(self, name: str) -> ServerTool | None:
        return next((tool for tool in self.tools if tool.name == name), None)


def serve(spec: ServerSpec) -> None:
    """Blocking stdio loop. Returns when the parent closes stdin."""
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            _write(_error(None, -32700, "parse error"))
            continue
        if not isinstance(message, dict):
            _write(_error(None, -32600, "invalid request"))
            continue
        response = _dispatch(spec, message)
        if response is not None:
            _write(response)


def _dispatch(spec: ServerSpec, message: dict[str, Any]) -> dict[str, Any] | None:
    method = message.get("method")
    request_id = message.get("id")
    # Notifications (no id) are fire-and-forget: no response, ever.
    is_notification = request_id is None
    if not isinstance(method, str):
        return None if is_notification else _error(request_id, -32600, "invalid request")
    params = message.get("params") or {}
    if not isinstance(params, dict):
        return None if is_notification else _error(request_id, -32602, "invalid params")

    if method == "initialize":
        return _result(
            request_id,
            {
                "protocolVersion": params.get("protocolVersion", PROTOCOL_VERSION),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": spec.name, "version": spec.version},
            },
        )
    if method == "ping":
        return _result(request_id, {})
    if method == "tools/list":
        return _result(
            request_id,
            {
                "tools": [
                    {
                        "name": tool.name,
                        "description": tool.description,
                        "inputSchema": tool.input_schema,
                    }
                    for tool in spec.tools
                ]
            },
        )
    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        tool = spec.tool(name) if isinstance(name, str) else None
        if tool is None:
            return _error(request_id, -32602, f"unknown tool {name!r}")
        if not isinstance(arguments, dict):
            return _result(request_id, _tool_error("arguments must be an object"))
        try:
            payload = tool.handler(arguments)
        except (KeyError, ValueError, OSError, RuntimeError) as exc:
            return _result(request_id, _tool_error(str(exc)))
        return _result(request_id, _tool_content(payload))
    if method == "notifications/initialized":
        return None
    return None if is_notification else _error(request_id, -32601, f"unknown method {method!r}")


def _tool_content(payload: Any) -> dict[str, Any]:
    text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    return {"content": [{"type": "text", "text": text}], "isError": False}


def _tool_error(message: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": message}], "isError": True}


def _result(request_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _write(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()
