"""Tool registry: allowlists, risk policy, approval, audit and sandbox boundary."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from app.agents.shared.tool_registry import (
    BUILTIN_SERVER,
    SANDBOX_TOOL,
    ToolAllowlistEntry,
    ToolApprovalRequiredError,
    ToolCallContext,
    ToolForbiddenError,
    ToolNotAllowedError,
    ToolRegistry,
    args_digest,
)
from app.core.config import Settings
from app.integrations.mcp_client import McpCallResult
from app.integrations.sandbox import SandboxResult


class FakeMcpClient:
    def __init__(self, result: McpCallResult) -> None:
        self.result = result
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> McpCallResult:
        self.calls.append((name, arguments))
        return self.result


class FakePool:
    def __init__(self, client: FakeMcpClient) -> None:
        self._client = client
        self.closed = False

    async def client(self, server: str) -> FakeMcpClient:
        return self._client

    async def close_all(self) -> None:
        self.closed = True


class FakeSandbox:
    def __init__(self) -> None:
        self.specs: list[Any] = []
        self.workspace_files: list[dict[str, str]] = []

    async def run(self, spec: Any) -> SandboxResult:
        self.specs.append(spec)
        self.workspace_files.append(
            {
                path.name: path.read_text(encoding="utf-8")
                for path in Path(spec.workspace).iterdir()  # noqa: ASYNC240
                if path.is_file()
            }
        )
        return SandboxResult(exit_code=0, stdout="ok", stderr="", timed_out=False, duration_ms=3)


def _entry(
    tool: str,
    *,
    server: str = "web-search",
    agents: tuple[str, ...] = ("research_analyst",),
    risk: str = "auto",
) -> ToolAllowlistEntry:
    return ToolAllowlistEntry(
        server=server,
        tool_name=tool,
        allowed_agents=frozenset(agents),
        risk_class=risk,
    )


def _settings(tmp_path: Path, *, sandbox_policy: str = "auto") -> Settings:
    return Settings(artifacts_dir=str(tmp_path), sandbox_exec_policy=sandbox_policy)


def test_get_tools_filters_by_agent_and_forbidden() -> None:
    registry = ToolRegistry(
        allowlist=(
            _entry("search"),
            _entry("danger", risk="forbidden"),
            _entry("write_file", server="filesystem", agents=("software_engineer",)),
        )
    )

    assert [tool.name for tool in registry.get_tools("research_analyst")] == ["search"]
    assert [tool.name for tool in registry.get_tools("software_engineer")] == ["write_file"]
    assert registry.get_tools("qa_engineer") == []


async def test_not_allowed_and_forbidden_are_denied_in_code() -> None:
    registry = ToolRegistry(
        allowlist=(_entry("search"), _entry("danger", risk="forbidden"))
    )
    with pytest.raises(ToolNotAllowedError):
        await registry.invoke("qa_engineer", "search", {})
    with pytest.raises(ToolForbiddenError):
        await registry.invoke("research_analyst", "danger", {})


async def test_auto_tool_runs_through_mcp_and_is_audited() -> None:
    client = FakeMcpClient(McpCallResult(ok=True, content="results"))
    audited: list[tuple[Any, ...]] = []

    async def sink(*args: Any) -> None:
        audited.append(args)

    registry = ToolRegistry(
        pool=FakePool(client),  # type: ignore[arg-type]
        allowlist=(_entry("search"),),
        audit_sink=sink,
    )
    context = ToolCallContext(agent="research_analyst", workflow_id=uuid4())

    result = await registry.invoke(
        "research_analyst", "search", {"query": "x"}, context=context
    )

    assert result.ok and result.content == "results"
    assert result.source_label == "web-search/search"
    assert client.calls == [("search", {"query": "x"})]
    assert len(audited) == 1
    assert audited[0][1:4] == ("web-search", "search", args_digest({"query": "x"}))
    assert audited[0][4] == "success"


async def test_failed_tool_result_is_audited_as_error() -> None:
    client = FakeMcpClient(McpCallResult(ok=False, content="boom", is_error=True))
    statuses: list[str] = []

    async def sink(*args: Any) -> None:
        statuses.append(args[4])

    registry = ToolRegistry(
        pool=FakePool(client),  # type: ignore[arg-type]
        allowlist=(_entry("search"),),
        audit_sink=sink,
    )

    result = await registry.invoke("research_analyst", "search", {"query": "x"})

    assert result.ok is False
    assert statuses == ["error"]


async def test_approval_required_is_scoped_to_one_task() -> None:
    client = FakeMcpClient(McpCallResult(ok=True, content="written"))
    decisions = iter([False, True, True])

    async def approve(*_args: Any) -> bool:
        return next(decisions)

    registry = ToolRegistry(
        pool=FakePool(client),  # type: ignore[arg-type]
        allowlist=(
            _entry(
                "write_file",
                server="filesystem",
                agents=("software_engineer",),
                risk="approval_required",
            ),
        ),
        approval_handler=approve,
    )
    task_id = uuid4()
    context = ToolCallContext(agent="software_engineer", task_id=task_id)

    with pytest.raises(ToolApprovalRequiredError):
        await registry.invoke("software_engineer", "write_file", {"path": "a"}, context=context)

    first = await registry.invoke(
        "software_engineer", "write_file", {"path": "a"}, context=context
    )
    # Second call in the same task is auto: the handler is not consulted again.
    second = await registry.invoke(
        "software_engineer", "write_file", {"path": "a"}, context=context
    )

    assert first.ok and second.ok
    assert len(client.calls) == 2


async def test_approval_required_without_handler_denies() -> None:
    registry = ToolRegistry(
        allowlist=(
            _entry(
                "write_file",
                server="filesystem",
                agents=("software_engineer",),
                risk="approval_required",
            ),
        )
    )
    with pytest.raises(ToolApprovalRequiredError):
        await registry.invoke("software_engineer", "write_file", {"path": "a"})


async def test_sandbox_builtin_runs_in_temp_workspace_and_cleans_up(tmp_path: Path) -> None:
    sandbox = FakeSandbox()
    registry = ToolRegistry(
        sandbox=sandbox,  # type: ignore[arg-type]
        allowlist=(
            _entry(
                SANDBOX_TOOL,
                server=BUILTIN_SERVER,
                agents=("software_engineer",),
                risk="approval_required",
            ),
        ),
        settings=_settings(tmp_path),
    )

    result = await registry.invoke(
        "software_engineer",
        SANDBOX_TOOL,
        {"command": ["python", "main.py"], "files": {"main.py": "print('hi')"}},
    )

    assert result.ok is True
    assert sandbox.specs[0].command == ["python", "main.py"]
    assert sandbox.workspace_files == [{"main.py": "print('hi')"}]
    assert not Path(sandbox.specs[0].workspace).exists()  # noqa: ASYNC240
    assert result.meta["exit_code"] == 0


async def test_sandbox_builtin_honours_approval_policy(tmp_path: Path) -> None:
    registry = ToolRegistry(
        sandbox=FakeSandbox(),  # type: ignore[arg-type]
        allowlist=(
            _entry(
                SANDBOX_TOOL,
                server=BUILTIN_SERVER,
                agents=("software_engineer",),
                risk="approval_required",
            ),
        ),
        settings=_settings(tmp_path, sandbox_policy="approval_required"),
    )
    with pytest.raises(ToolApprovalRequiredError):
        await registry.invoke("software_engineer", SANDBOX_TOOL, {"command": ["python"]})


async def test_sandbox_rejects_escaping_file_paths(tmp_path: Path) -> None:
    sandbox = FakeSandbox()
    registry = ToolRegistry(
        sandbox=sandbox,  # type: ignore[arg-type]
        allowlist=(
            _entry(
                SANDBOX_TOOL,
                server=BUILTIN_SERVER,
                agents=("software_engineer",),
            ),
        ),
        settings=_settings(tmp_path),
    )

    result = await registry.invoke(
        "software_engineer",
        SANDBOX_TOOL,
        {"command": ["python"], "files": {"../escape.py": "x"}},
    )

    assert result.ok is False
    assert "escapes the workspace" in result.content
    assert sandbox.specs == []


def test_args_digest_redacts_secret_values() -> None:
    assert args_digest({"token": "one", "query": "x"}) == args_digest(
        {"token": "two", "query": "x"}
    )
    assert args_digest({"query": "x"}) != args_digest({"query": "y"})
