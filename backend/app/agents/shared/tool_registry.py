"""Allowlist-aware tool registry: the only path from an agent to a tool.

``docs/TOOLS_AND_MCP.md`` is the contract:

- tools are filtered by the ``mcp_tools`` allowlist (agent identity + risk class);
- every call is audited (server, tool, redacted-args digest, status, duration);
- ``forbidden`` is denied in code, ``approval_required`` needs a human (the
  sandbox may be configured ``auto`` for development);
- the sandbox is a built-in tool backed by ``SandboxClient`` — never an MCP
  server process, so generated code still executes behind the hard boundary.

Adding a capability is an allowlist row + a server config; agent code does not
change. The registry is process-wide and configured at application startup.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
import tempfile
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.shared.tools import (
    RISK_APPROVAL_REQUIRED,
    RISK_FORBIDDEN,
    ToolResult,
)
from app.core.config import Settings, get_settings
from app.core.logging import log_extra
from app.db.models import McpTool
from app.integrations.mcp_client import (
    McpCallResult,
    McpClientPool,
    McpError,
    McpToolSpec,
    load_server_configs,
)
from app.integrations.sandbox import (
    SandboxClient,
    SandboxError,
    SandboxSpec,
    get_sandbox_client,
)

logger = logging.getLogger(__name__)

BUILTIN_SERVER = "builtin"
SANDBOX_TOOL = "sandbox-exec"
MAX_SANDBOX_FILES = 50
MAX_SANDBOX_FILE_BYTES = 200_000
_SECRET_KEY = re.compile(
    r"(secret|token|password|passwd|api[_-]?key|authorization|cookie|credential)", re.I
)


class ToolError(RuntimeError):
    """Base class for registry policy failures."""


class ToolNotAllowedError(ToolError):
    """The tool is not in this agent's allowlist (or does not exist)."""


class ToolForbiddenError(ToolError):
    """The allowlist marks the tool ``forbidden``."""


class ToolApprovalRequiredError(ToolError):
    """The tool needs a human approval that was not granted."""


@dataclass(frozen=True)
class ToolCallContext:
    """Who is calling, for approval scoping and audit attribution."""

    agent: str
    agent_run_id: UUID | None = None
    workflow_id: UUID | None = None
    task_id: UUID | None = None


@dataclass(frozen=True)
class ToolAllowlistEntry:
    server: str
    tool_name: str
    allowed_agents: frozenset[str]
    risk_class: str


@dataclass(frozen=True)
class Tool:
    """A ready tool bound to an agent identity; execution stays in the registry."""

    server: str
    name: str
    description: str
    risk_class: str
    input_schema: dict[str, Any]
    _registry: ToolRegistry = field(repr=False, compare=False)
    _context: ToolCallContext | None = field(default=None, repr=False, compare=False)

    async def __call__(self, args: dict[str, Any]) -> ToolResult:
        return await self._registry._execute(self, args, self._context)


AuditSink = Callable[
    [ToolCallContext, str, str, str | None, str, int | None], Awaitable[None]
]
ApprovalHandler = Callable[[Tool, dict[str, Any], ToolCallContext], Awaitable[bool]]


class ToolRegistry:
    def __init__(
        self,
        *,
        pool: McpClientPool | None = None,
        sandbox: SandboxClient | None = None,
        allowlist: Iterable[ToolAllowlistEntry] = (),
        audit_sink: AuditSink | None = None,
        approval_handler: ApprovalHandler | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._pool = pool
        self._sandbox = sandbox
        self._allowlist: tuple[ToolAllowlistEntry, ...] = tuple(allowlist)
        self._audit_sink = audit_sink
        self._approval_handler = approval_handler
        self._settings = settings
        self._specs: dict[tuple[str, str], McpToolSpec] = dict(_BUILTIN_SPECS)
        self._approved: set[tuple[str, str, str]] = set()

    # -- configuration ---------------------------------------------------------

    def set_allowlist(self, entries: Iterable[ToolAllowlistEntry]) -> None:
        self._allowlist = tuple(entries)

    async def load_allowlist(self, session: AsyncSession) -> None:
        """Read the ``mcp_tools`` table (deny-by-default when it is empty)."""
        rows = list((await session.execute(select(McpTool))).scalars())
        self.set_allowlist(
            ToolAllowlistEntry(
                server=row.server,
                tool_name=row.tool_name,
                allowed_agents=frozenset(row.allowed_agents or ()),
                risk_class=row.risk_class,
            )
            for row in rows
        )

    async def refresh_tools(self) -> dict[str, str]:
        """Start allowlisted MCP servers and cache their advertised schemas.

        A server that cannot start is reported, not fatal: the rest of the
        platform keeps working and the tool simply stays unavailable.
        """
        if self._pool is None:
            return {}
        errors: dict[str, str] = {}
        servers = sorted(
            {entry.server for entry in self._allowlist if entry.server != BUILTIN_SERVER}
        )
        for server in servers:
            try:
                client = await self._pool.client(server)
                for spec in await client.list_tools():
                    self._specs[(spec.server, spec.name)] = spec
            except McpError as exc:
                errors[server] = str(exc)
                logger.warning(
                    "MCP server unavailable",
                    extra=log_extra(server=server, error=str(exc)),
                )
        return errors

    # -- lookup ----------------------------------------------------------------

    def get_tools(
        self, agent: str, *, context: ToolCallContext | None = None
    ) -> list[Tool]:
        """Allowlisted, non-forbidden tools for ``agent`` (never raw MCP calls)."""
        bound = context or ToolCallContext(agent=agent)
        tools: list[Tool] = []
        seen: set[str] = set()
        for entry in self._allowlist:
            if entry.risk_class == RISK_FORBIDDEN:
                continue
            if agent not in entry.allowed_agents or entry.tool_name in seen:
                continue
            tools.append(self._make_tool(entry, bound))
            seen.add(entry.tool_name)
        return tools

    def get_tool(
        self, agent: str, name: str, *, context: ToolCallContext | None = None
    ) -> Tool:
        for tool in self.get_tools(agent, context=context):
            if tool.name == name:
                return tool
        # A forbidden tool is deliberately absent from ``get_tools`` (agents can
        # never hold one), but invoking it must fail as forbidden — not as an
        # unknown tool — so policy violations are explicit in the audit trail.
        entry = next(
            (
                entry
                for entry in self._allowlist
                if entry.tool_name == name and agent in entry.allowed_agents
            ),
            None,
        )
        if entry is not None and entry.risk_class == RISK_FORBIDDEN:
            return self._make_tool(entry, context or ToolCallContext(agent=agent))
        raise ToolNotAllowedError(f"tool {name!r} is not allowed for agent {agent!r}")

    def _make_tool(self, entry: ToolAllowlistEntry, context: ToolCallContext) -> Tool:
        spec = self._specs.get((entry.server, entry.tool_name))
        return Tool(
            server=entry.server,
            name=entry.tool_name,
            description=spec.description if spec else entry.tool_name,
            risk_class=entry.risk_class,
            input_schema=dict(spec.input_schema) if spec else {},
            _registry=self,
            _context=context,
        )

    async def invoke(
        self,
        agent: str,
        name: str,
        args: dict[str, Any],
        *,
        context: ToolCallContext | None = None,
    ) -> ToolResult:
        tool = self.get_tool(agent, name, context=context)
        return await self._execute(tool, args, tool._context)

    # -- execution -------------------------------------------------------------

    async def _execute(
        self, tool: Tool, args: dict[str, Any], context: ToolCallContext | None
    ) -> ToolResult:
        context = context or ToolCallContext(agent="unknown")
        entry = self._entry(tool.server, tool.name)
        if entry is None or context.agent not in entry.allowed_agents:
            raise ToolNotAllowedError(
                f"tool {tool.name!r} is not allowed for agent {context.agent!r}"
            )
        digest = args_digest(args)
        started = time.monotonic()
        status = "error"
        try:
            if entry.risk_class == RISK_FORBIDDEN:
                status = "forbidden"
                raise ToolForbiddenError(f"tool {tool.name!r} is forbidden")
            await self._check_approval(tool, entry, args, context)
            try:
                if tool.server == BUILTIN_SERVER:
                    result = await self._run_builtin(tool, args)
                else:
                    result = await self._run_mcp(tool, args)
            except McpError as exc:
                result = ToolResult(
                    ok=False,
                    content=f"tool unavailable: {exc}",
                    source_label=f"{tool.server}/{tool.name}",
                    meta={"error": type(exc).__name__},
                )
            except SandboxError as exc:
                result = ToolResult(
                    ok=False,
                    content=f"sandbox unavailable: {exc}",
                    source_label=f"{tool.server}/{tool.name}",
                    meta={"error": type(exc).__name__},
                )
            except ToolError as exc:
                result = ToolResult(
                    ok=False,
                    content=str(exc),
                    source_label=f"{tool.server}/{tool.name}",
                    meta={"error": type(exc).__name__},
                )
            status = "success" if result.ok else "error"
            return result
        finally:
            await self._audit(
                context,
                tool.server,
                tool.name,
                digest,
                status,
                int((time.monotonic() - started) * 1000),
            )

    async def _check_approval(
        self,
        tool: Tool,
        entry: ToolAllowlistEntry,
        args: dict[str, Any],
        context: ToolCallContext,
    ) -> None:
        if entry.risk_class != RISK_APPROVAL_REQUIRED:
            return
        settings = self._settings or get_settings()
        if (
            tool.server == BUILTIN_SERVER
            and tool.name == SANDBOX_TOOL
            and settings.sandbox_exec_policy == "auto"
        ):
            return
        scope = str(context.task_id or context.agent_run_id or "")
        key = (scope, tool.server, tool.name)
        if scope and key in self._approved:
            return
        if self._approval_handler is None:
            raise ToolApprovalRequiredError(
                f"tool {tool.server}/{tool.name} requires approval"
            )
        if not await self._approval_handler(tool, args, context):
            raise ToolApprovalRequiredError(
                f"approval rejected for tool {tool.server}/{tool.name}"
            )
        if scope:
            self._approved.add(key)

    async def _run_mcp(self, tool: Tool, args: dict[str, Any]) -> ToolResult:
        if self._pool is None:
            raise McpError("no MCP client pool configured")
        client = await self._pool.client(tool.server)
        call: McpCallResult = await client.call_tool(tool.name, args)
        return ToolResult(
            ok=call.ok,
            content=call.content,
            source_label=f"{tool.server}/{tool.name}",
            meta={"is_error": call.is_error, **call.meta},
        )

    async def _run_builtin(self, tool: Tool, args: dict[str, Any]) -> ToolResult:
        if tool.name != SANDBOX_TOOL:
            raise ToolError(f"unknown built-in tool {tool.name!r}")
        return await self._run_sandbox(args)

    async def _run_sandbox(self, args: dict[str, Any]) -> ToolResult:
        command = args.get("command")
        if (
            not isinstance(command, list)
            or not command
            or not all(isinstance(part, str) and part for part in command)
        ):
            return ToolResult(
                ok=False,
                content="command must be a non-empty list of strings (argv, not a shell)",
                source_label=f"{BUILTIN_SERVER}/{SANDBOX_TOOL}",
            )
        files = args.get("files") or {}
        if not isinstance(files, dict) or len(files) > MAX_SANDBOX_FILES:
            return ToolResult(
                ok=False,
                content=f"files must be an object with at most {MAX_SANDBOX_FILES} entries",
                source_label=f"{BUILTIN_SERVER}/{SANDBOX_TOOL}",
            )
        settings = self._settings or get_settings()
        run_root = Path(settings.artifacts_dir) / "sandbox_runs"
        run_root.mkdir(parents=True, exist_ok=True)
        workspace = Path(tempfile.mkdtemp(prefix=f"{uuid4().hex[:12]}-", dir=run_root))
        try:
            for relative, content in files.items():
                target = _safe_relative_file(workspace, relative)
                if not isinstance(content, str):
                    return ToolResult(
                        ok=False,
                        content=f"file {relative!r} content must be a string",
                        source_label=f"{BUILTIN_SERVER}/{SANDBOX_TOOL}",
                    )
                if len(content.encode("utf-8")) > MAX_SANDBOX_FILE_BYTES:
                    return ToolResult(
                        ok=False,
                        content=f"file {relative!r} exceeds {MAX_SANDBOX_FILE_BYTES} bytes",
                        source_label=f"{BUILTIN_SERVER}/{SANDBOX_TOOL}",
                    )
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
            timeout = args.get("timeout_seconds")
            result = await self._sandbox_client().run(
                SandboxSpec(
                    command=list(command),
                    workspace=workspace,
                    timeout_seconds=float(timeout) if timeout is not None else None,
                )
            )
            return ToolResult(
                ok=result.exit_code == 0,
                content=json.dumps(
                    {
                        "exit_code": result.exit_code,
                        "stdout": result.stdout,
                        "stderr": result.stderr,
                        "timed_out": result.timed_out,
                        "duration_ms": result.duration_ms,
                    }
                ),
                source_label=f"{BUILTIN_SERVER}/{SANDBOX_TOOL}",
                meta={"exit_code": result.exit_code, "timed_out": result.timed_out},
            )
        finally:
            shutil.rmtree(workspace, ignore_errors=True)

    def _sandbox_client(self) -> SandboxClient:
        if self._sandbox is None:
            self._sandbox = get_sandbox_client()
        return self._sandbox

    def _entry(self, server: str, tool_name: str) -> ToolAllowlistEntry | None:
        return next(
            (
                entry
                for entry in self._allowlist
                if entry.server == server and entry.tool_name == tool_name
            ),
            None,
        )

    async def _audit(
        self,
        context: ToolCallContext,
        server: str,
        tool_name: str,
        digest: str | None,
        status: str,
        duration_ms: int,
    ) -> None:
        if self._audit_sink is None:
            return
        try:
            await self._audit_sink(
                context, server, tool_name, digest, status, duration_ms
            )
        except Exception as exc:  # noqa: BLE001  # auditing must not break the call
            logger.error(
                "tool call audit failed",
                extra=log_extra(
                    agent=context.agent, server=server, tool=tool_name, error=str(exc)
                ),
            )

    async def aclose(self) -> None:
        if self._pool is not None:
            await self._pool.close_all()


def args_digest(args: Mapping[str, Any]) -> str:
    """Stable SHA-256 of redacted args (never store raw tool arguments)."""
    canonical = json.dumps(
        _redact(dict(args)), sort_keys=True, ensure_ascii=False, default=str
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: "***" if _SECRET_KEY.search(str(key)) else _redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact(item) for item in value]
    return value


def _safe_relative_file(root: Path, relative: Any) -> Path:
    if not isinstance(relative, str) or not relative.strip():
        raise ToolError("sandbox file path must be a non-empty relative path")
    path = PurePosixPath(relative.replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ToolError(f"sandbox file path escapes the workspace: {relative!r}")
    return root.joinpath(*path.parts)


_BUILTIN_SPECS: dict[tuple[str, str], McpToolSpec] = {
    (BUILTIN_SERVER, SANDBOX_TOOL): McpToolSpec(
        server=BUILTIN_SERVER,
        name=SANDBOX_TOOL,
        description=(
            "Run an argv command in an ephemeral, network-isolated Docker sandbox "
            "with the supplied files in its workspace."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "command": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "argv (never a shell string)",
                },
                "files": {
                    "type": "object",
                    "additionalProperties": {"type": "string"},
                    "description": "relative path -> UTF-8 content",
                },
                "timeout_seconds": {"type": "number"},
            },
            "required": ["command"],
        },
    )
}


# -- process-wide registry (mirrors the other integrations' lifecycle) ------------

_registry: ToolRegistry | None = None


def configure_tool_registry(registry: ToolRegistry) -> None:
    """Install a registry (application startup or a test double)."""
    global _registry
    _registry = registry


def get_tool_registry() -> ToolRegistry:
    global _registry
    if _registry is None:
        _registry = ToolRegistry()
    return _registry


async def init_tool_registry(settings: Settings | None = None) -> ToolRegistry:
    """Startup seam: pool + DB allowlist + advertised tool schemas."""
    from app.db.session import get_session_factory
    from app.services.tool_audit import DbToolAuditSink

    settings = settings or get_settings()
    pool = McpClientPool(load_server_configs(settings))
    registry = ToolRegistry(
        pool=pool,
        audit_sink=DbToolAuditSink(get_session_factory()),
        settings=settings,
    )
    try:
        async with get_session_factory()() as session:
            await registry.load_allowlist(session)
    except Exception as exc:  # noqa: BLE001  # DB down: deny-by-default, keep running
        logger.warning(
            "tool allowlist unavailable; tools disabled", extra=log_extra(error=str(exc))
        )
    await registry.refresh_tools()
    configure_tool_registry(registry)
    return registry


async def close_tool_registry() -> None:
    global _registry
    registry, _registry = _registry, None
    if registry is not None:
        await registry.aclose()
