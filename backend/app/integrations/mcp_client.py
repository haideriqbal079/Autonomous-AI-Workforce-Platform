"""MCP client: lifecycle, health, retries and timeouts for tool servers.

One :class:`McpClient` per server (docs/TOOLS_AND_MCP.md). The client speaks
MCP's JSON-RPC 2.0 stdio framing, so servers are ordinary subprocesses that
never share the worker's address space. Agents never see this module: the tool
registry hands them allowlisted ``Tool`` objects.

Failure model:

- ``McpUnavailableError`` — the server could not be started / the process died.
- ``McpTimeoutError`` — a request exceeded the configured deadline.
- ``McpProtocolError`` — the server answered with a JSON-RPC error or garbage.

Transport failures are retried once (fresh process) because an MCP server is
stateless between tool calls; protocol errors are not retried (they would just
fail again).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import queue
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.core.config import Settings, get_settings
from app.core.logging import log_extra

logger = logging.getLogger(__name__)

PROTOCOL_VERSION = "2024-11-05"
CLIENT_NAME = "autonomous-ai-workforce"
DEFAULT_TIMEOUT_SECONDS = 20.0
DEFAULT_MAX_RETRIES = 1
MAX_STDERR_BYTES = 8_000
_SAFE_PARENT_ENV = frozenset(
    {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL"}
)


def _server_environment(config: McpServerConfig) -> dict[str, str]:
    """Pass runtime essentials and explicit config, never worker secrets."""
    env = {key: value for key, value in os.environ.items() if key.upper() in _SAFE_PARENT_ENV}
    env.update(config.env)
    return env


class McpError(RuntimeError):
    """Base class for MCP client failures."""


class McpUnavailableError(McpError):
    """The server process is missing, dead, or failed its handshake."""


class McpTimeoutError(McpError):
    """A request did not complete before its deadline."""


class McpProtocolError(McpError):
    """The server returned a JSON-RPC error or an invalid response."""


@dataclass(frozen=True)
class McpServerConfig:
    """How to launch one MCP server. ``env`` explicitly adds server variables."""

    name: str
    command: str
    args: tuple[str, ...] = ()
    env: Mapping[str, str] = field(default_factory=dict)
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    max_retries: int = DEFAULT_MAX_RETRIES
    enabled: bool = True


@dataclass(frozen=True)
class McpToolSpec:
    """A tool advertised by ``tools/list`` (schema only, no execution)."""

    server: str
    name: str
    description: str
    input_schema: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class McpCallResult:
    """Normalized ``tools/call`` outcome. Tool errors are data, not exceptions."""

    ok: bool
    content: str
    is_error: bool = False
    meta: dict[str, Any] = field(default_factory=dict)


class McpTransport(Protocol):
    """Minimal transport seam so tests can inject an in-process server."""

    async def start(self) -> None: ...

    async def close(self) -> None: ...

    async def request(self, method: str, params: dict[str, Any] | None = None) -> Any: ...


class StdioMcpTransport:
    """Newline-delimited JSON-RPC over a child process' stdin/stdout."""

    def __init__(self, config: McpServerConfig) -> None:
        self._config = config
        self._process: asyncio.subprocess.Process | None = None
        self._stderr: list[str] = []
        self._stderr_task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()
        self._next_id = 0

    async def start(self) -> None:
        if self._process is not None and self._process.returncode is None:
            return
        env = _server_environment(self._config)
        try:
            self._process = await asyncio.create_subprocess_exec(
                self._config.command,
                *self._config.args,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
            )
        except OSError as exc:
            raise McpUnavailableError(
                f"MCP server {self._config.name!r} failed to start: {exc}"
            ) from exc
        self._stderr_task = asyncio.create_task(self._drain_stderr())
        try:
            await self.request(
                "initialize",
                {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": CLIENT_NAME, "version": "1"},
                },
            )
            await self._notify("notifications/initialized", {})
        except McpError:
            await self.close()
            raise

    async def close(self) -> None:
        process, self._process = self._process, None
        if self._stderr_task is not None:
            self._stderr_task.cancel()
            self._stderr_task = None
        if process is None:
            return
        if process.stdin is not None:
            process.stdin.close()
        if process.returncode is None:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), timeout=5.0)
            except TimeoutError:
                process.kill()
                await process.wait()

    async def request(self, method: str, params: dict[str, Any] | None = None) -> Any:
        process = self._process
        if process is None or process.returncode is not None:
            raise McpUnavailableError(f"MCP server {self._config.name!r} is not running")
        timeout = self._config.timeout_seconds
        async with self._lock:
            self._next_id += 1
            request_id = self._next_id
            payload = {"jsonrpc": "2.0", "id": request_id, "method": method}
            if params is not None:
                payload["params"] = params
            try:
                return await asyncio.wait_for(
                    self._roundtrip(process, request_id, payload), timeout=timeout
                )
            except TimeoutError as exc:
                raise McpTimeoutError(
                    f"MCP server {self._config.name!r} timed out on {method!r}"
                ) from exc

    async def _roundtrip(
        self, process: asyncio.subprocess.Process, request_id: int, payload: dict[str, Any]
    ) -> Any:
        assert process.stdin is not None and process.stdout is not None
        process.stdin.write((json.dumps(payload) + "\n").encode("utf-8"))
        await process.stdin.drain()
        while True:
            line = await process.stdout.readline()
            if not line:
                detail = "".join(self._stderr[-MAX_STDERR_BYTES:]).strip()
                raise McpUnavailableError(
                    f"MCP server {self._config.name!r} exited"
                    + (f": {detail}" if detail else "")
                )
            try:
                message = json.loads(line)
            except json.JSONDecodeError as exc:
                raise McpProtocolError(
                    f"MCP server {self._config.name!r} sent invalid JSON"
                ) from exc
            # Ignore server-initiated notifications (no id); wait for our reply.
            if message.get("id") != request_id:
                continue
            if "error" in message:
                error = message["error"]
                raise McpProtocolError(
                    f"MCP server {self._config.name!r} returned error "
                    f"{error.get('code')}: {error.get('message')}"
                )
            return message.get("result")

    async def _notify(self, method: str, params: dict[str, Any]) -> None:
        process = self._process
        if process is None or process.stdin is None:
            raise McpUnavailableError(f"MCP server {self._config.name!r} is not running")
        process.stdin.write(
            (json.dumps({"jsonrpc": "2.0", "method": method, "params": params}) + "\n").encode(
                "utf-8"
            )
        )
        await process.stdin.drain()

    async def _drain_stderr(self) -> None:
        process = self._process
        if process is None or process.stderr is None:
            return
        while chunk := await process.stderr.read(4096):
            text = chunk.decode("utf-8", errors="replace")
            self._stderr.append(text)
            # Bound memory: keep only the most recent stderr tail.
            joined = "".join(self._stderr)
            if len(joined) > MAX_STDERR_BYTES:
                self._stderr = [joined[-MAX_STDERR_BYTES:]]


class ThreadedStdioMcpTransport:
    """Stdio transport for Windows selector loops (used by arq on Windows).

    ``asyncio.create_subprocess_exec`` requires a Proactor loop on Windows,
    while arq uses a selector loop for its worker lifecycle. A background
    reader thread per pipe keeps blocking pipe reads off the worker loop and
    preserves the same newline JSON-RPC protocol and request timeout behavior.
    """

    def __init__(self, config: McpServerConfig) -> None:
        self._config = config
        self._process: subprocess.Popen[bytes] | None = None
        self._stdout_lines: queue.Queue[bytes | None] = queue.Queue()
        self._stderr = ""
        self._stderr_lock = threading.Lock()
        self._lock = asyncio.Lock()
        self._next_id = 0
        self._threads: list[threading.Thread] = []

    async def start(self) -> None:
        if self._process is not None and self._process.poll() is None:
            return
        env = _server_environment(self._config)
        try:
            self._process = await asyncio.to_thread(self._start_sync, env)
        except OSError as exc:
            raise McpUnavailableError(
                f"MCP server {self._config.name!r} failed to start: {exc}"
            ) from exc
        try:
            await self.request(
                "initialize",
                {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": CLIENT_NAME, "version": "1"},
                },
            )
            await self._notify("notifications/initialized", {})
        except McpError:
            await self.close()
            raise

    def _start_sync(self, env: dict[str, str]) -> subprocess.Popen[bytes]:
        process = subprocess.Popen(
            [self._config.command, *self._config.args],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            bufsize=0,
        )
        stdout_thread = threading.Thread(
            target=self._read_stdout, args=(process,), daemon=True
        )
        stderr_thread = threading.Thread(
            target=self._read_stderr, args=(process,), daemon=True
        )
        self._threads = [stdout_thread, stderr_thread]
        for thread in self._threads:
            thread.start()
        return process

    async def close(self) -> None:
        process, self._process = self._process, None
        if process is not None:
            await asyncio.to_thread(self._close_sync, process)

    @staticmethod
    def _close_sync(process: subprocess.Popen[bytes]) -> None:
        if process.stdin is not None:
            try:
                process.stdin.close()
            except OSError:
                pass
        if process.poll() is None:
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
        for pipe in (process.stdout, process.stderr):
            if pipe is not None:
                pipe.close()

    def _read_stdout(self, process: subprocess.Popen[bytes]) -> None:
        assert process.stdout is not None
        try:
            for line in iter(process.stdout.readline, b""):
                self._stdout_lines.put(line)
        finally:
            self._stdout_lines.put(None)

    def _read_stderr(self, process: subprocess.Popen[bytes]) -> None:
        assert process.stderr is not None
        while chunk := process.stderr.read(4096):
            with self._stderr_lock:
                self._stderr = (self._stderr + chunk.decode("utf-8", errors="replace"))[
                    -MAX_STDERR_BYTES:
                ]

    def _stderr_detail(self) -> str:
        with self._stderr_lock:
            return self._stderr.strip()

    async def request(self, method: str, params: dict[str, Any] | None = None) -> Any:
        process = self._process
        if process is None or process.poll() is not None:
            raise McpUnavailableError(
                f"MCP server {self._config.name!r} is not running: {self._stderr_detail()}"
            )
        async with self._lock:
            self._next_id += 1
            request_id = self._next_id
            payload: dict[str, Any] = {
                "jsonrpc": "2.0",
                "id": request_id,
                "method": method,
            }
            if params is not None:
                payload["params"] = params
            try:
                return await asyncio.to_thread(
                    self._roundtrip, process, request_id, payload
                )
            except TimeoutError as exc:
                raise McpTimeoutError(
                    f"MCP server {self._config.name!r} timed out on {method!r}"
                ) from exc

    def _roundtrip(
        self,
        process: subprocess.Popen[bytes],
        request_id: int,
        payload: dict[str, Any],
    ) -> Any:
        assert process.stdin is not None
        process.stdin.write((json.dumps(payload) + "\n").encode("utf-8"))
        process.stdin.flush()
        deadline = time.monotonic() + self._config.timeout_seconds
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            try:
                line = self._stdout_lines.get(timeout=remaining)
            except queue.Empty as exc:
                raise TimeoutError from exc
            if line is None:
                detail = self._stderr_detail()
                raise McpUnavailableError(
                    f"MCP server {self._config.name!r} exited"
                    + (f": {detail}" if detail else "")
                )
            try:
                message = json.loads(line)
            except json.JSONDecodeError as exc:
                raise McpProtocolError(
                    f"MCP server {self._config.name!r} sent invalid JSON"
                ) from exc
            if not isinstance(message, dict):
                raise McpProtocolError(
                    f"MCP server {self._config.name!r} sent an invalid response"
                )
            if message.get("id") != request_id:
                continue
            if "error" in message:
                error = message["error"]
                if not isinstance(error, dict):
                    raise McpProtocolError(
                        f"MCP server {self._config.name!r} returned an invalid error"
                    )
                raise McpProtocolError(
                    f"MCP server {self._config.name!r} returned error "
                    f"{error.get('code')}: {error.get('message')}"
                )
            return message.get("result")

    async def _notify(self, method: str, params: dict[str, Any]) -> None:
        process = self._process
        if process is None or process.stdin is None:
            raise McpUnavailableError(f"MCP server {self._config.name!r} is not running")
        payload = {"jsonrpc": "2.0", "method": method, "params": params}
        await asyncio.to_thread(self._write_sync, process, payload)

    @staticmethod
    def _write_sync(
        process: subprocess.Popen[bytes], payload: dict[str, Any]
    ) -> None:
        assert process.stdin is not None
        process.stdin.write((json.dumps(payload) + "\n").encode("utf-8"))
        process.stdin.flush()


TransportFactory = Callable[[McpServerConfig], McpTransport]


def _default_transport(config: McpServerConfig) -> McpTransport:
    if sys.platform == "win32":
        return ThreadedStdioMcpTransport(config)
    return StdioMcpTransport(config)


class McpClient:
    """One server connection: start on demand, retry transport failures once."""

    def __init__(
        self,
        config: McpServerConfig,
        *,
        transport_factory: TransportFactory | None = None,
    ) -> None:
        self.config = config
        self._transport_factory = transport_factory or _default_transport
        self._transport: McpTransport | None = None
        self._start_lock = asyncio.Lock()

    @property
    def started(self) -> bool:
        return self._transport is not None

    async def start(self) -> None:
        async with self._start_lock:
            if self._transport is not None:
                return
            transport = self._transport_factory(self.config)
            await transport.start()
            self._transport = transport
            logger.info(
                "MCP server connected", extra=log_extra(server=self.config.name)
            )

    async def close(self) -> None:
        transport, self._transport = self._transport, None
        if transport is not None:
            await transport.close()

    async def health(self) -> bool:
        try:
            await self.start()
            await self._request("ping", {})
            return True
        except McpError:
            return False

    async def list_tools(self) -> list[McpToolSpec]:
        result = await self._request("tools/list", {})
        tools = result.get("tools") if isinstance(result, dict) else None
        if not isinstance(tools, list):
            raise McpProtocolError(
                f"MCP server {self.config.name!r} returned an invalid tools/list"
            )
        specs: list[McpToolSpec] = []
        for tool in tools:
            if not isinstance(tool, dict) or not isinstance(tool.get("name"), str):
                continue
            specs.append(
                McpToolSpec(
                    server=self.config.name,
                    name=tool["name"],
                    description=str(tool.get("description", "")),
                    input_schema=dict(tool.get("inputSchema") or {}),
                )
            )
        return specs

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> McpCallResult:
        result = await self._request("tools/call", {"name": name, "arguments": arguments})
        if not isinstance(result, dict):
            raise McpProtocolError(
                f"MCP server {self.config.name!r} returned an invalid tools/call"
            )
        blocks = result.get("content")
        texts = [
            str(block.get("text", ""))
            for block in blocks or []
            if isinstance(block, dict) and block.get("type") == "text"
        ]
        is_error = bool(result.get("isError", False))
        return McpCallResult(
            ok=not is_error,
            content="\n".join(texts),
            is_error=is_error,
            meta={"structuredContent": result.get("structuredContent")},
        )

    async def _request(self, method: str, params: dict[str, Any]) -> Any:
        last_error: McpError | None = None
        for attempt in range(self.config.max_retries + 1):
            try:
                await self.start()
                assert self._transport is not None
                return await self._transport.request(method, params)
            except McpProtocolError:
                raise
            except McpError as exc:
                last_error = exc
                await self.close()
                if attempt < self.config.max_retries:
                    logger.warning(
                        "MCP request failed; restarting server once",
                        extra=log_extra(
                            server=self.config.name, method=method, error=str(exc)
                        ),
                    )
        assert last_error is not None
        raise last_error


class McpClientPool:
    """Lazy client-per-server pool; one instance is injected into the registry."""

    def __init__(
        self,
        configs: Mapping[str, McpServerConfig],
        *,
        transport_factory: TransportFactory | None = None,
    ) -> None:
        self._configs = dict(configs)
        self._transport_factory = transport_factory
        self._clients: dict[str, McpClient] = {}
        self._lock = asyncio.Lock()

    @property
    def server_names(self) -> list[str]:
        return sorted(name for name, config in self._configs.items() if config.enabled)

    def config(self, server: str) -> McpServerConfig:
        try:
            config = self._configs[server]
        except KeyError:
            raise McpUnavailableError(f"unknown MCP server {server!r}") from None
        if not config.enabled:
            raise McpUnavailableError(f"MCP server {server!r} is disabled")
        return config

    async def client(self, server: str) -> McpClient:
        config = self.config(server)
        async with self._lock:
            client = self._clients.get(server)
            if client is None:
                client = McpClient(config, transport_factory=self._transport_factory)
                self._clients[server] = client
        await client.start()
        return client

    async def close_all(self) -> None:
        async with self._lock:
            clients = list(self._clients.values())
            self._clients.clear()
        for client in clients:
            await client.close()


def _default_configs(settings: Settings) -> dict[str, McpServerConfig]:
    """In-repo first servers (docs/TOOLS_AND_MCP.md initial set)."""
    python = sys.executable
    return {
        "web-search": McpServerConfig(
            name="web-search",
            command=python,
            args=("-m", "app.mcp_servers.web_search"),
            timeout_seconds=settings.mcp_timeout_seconds,
            max_retries=settings.mcp_max_retries,
        ),
        "filesystem": McpServerConfig(
            name="filesystem",
            command=python,
            args=("-m", "app.mcp_servers.filesystem"),
            env={"MCP_FILESYSTEM_ROOT": settings.mcp_filesystem_root},
            timeout_seconds=settings.mcp_timeout_seconds,
            max_retries=settings.mcp_max_retries,
        ),
        "db-readonly": McpServerConfig(
            name="db-readonly",
            command=python,
            args=("-m", "app.mcp_servers.db_readonly"),
            env={"MCP_DB_PATH": settings.mcp_db_path},
            timeout_seconds=settings.mcp_timeout_seconds,
            max_retries=settings.mcp_max_retries,
        ),
    }


def load_server_configs(settings: Settings | None = None) -> dict[str, McpServerConfig]:
    """Defaults merged with ``MCP_SERVERS`` JSON overrides.

    An override is ``{server: {command?, args?, env?, enabled?, ...}}``; setting
    ``enabled=false`` disables a default server. Unknown servers can be added
    (a capability is an allowlist row + server config, never agent code).
    """
    settings = settings or get_settings()
    if not settings.mcp_enabled:
        return {}
    configs = _default_configs(settings)
    for name, override in (settings.mcp_servers or {}).items():
        if not isinstance(override, dict):
            continue
        base = configs.get(name)
        configs[name] = McpServerConfig(
            name=name,
            command=str(override.get("command", base.command if base else sys.executable)),
            args=tuple(override.get("args", base.args if base else ())),
            env={
                **(base.env if base else {}),
                **{str(k): str(v) for k, v in dict(override.get("env") or {}).items()},
            },
            timeout_seconds=float(
                override.get(
                    "timeout_seconds",
                    base.timeout_seconds if base else DEFAULT_TIMEOUT_SECONDS,
                )
            ),
            max_retries=int(
                override.get("max_retries", base.max_retries if base else DEFAULT_MAX_RETRIES)
            ),
            enabled=bool(override.get("enabled", base.enabled if base else True)),
        )
    return configs
