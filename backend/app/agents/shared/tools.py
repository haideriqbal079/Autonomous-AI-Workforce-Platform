"""Tool interface seam for agents.

Phase 1 slice: no external research tools are connected, and the Research
Analyst must say so honestly in its output. This module defines the minimal
interface that the MCP-backed tool registry (``docs/TOOLS_AND_MCP.md``) will
implement later: agents ask for tools by name, get back typed objects with an
explicit ``risk_class``, and the registry — not the agent — enforces allowlists.

Adding web-search later means: an MCP client in ``integrations/``, registry
entries in the ``mcp_tools`` table, and implementations of ``AgentTool`` here.
No changes to agent graphs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

RISK_AUTO = "auto"
RISK_APPROVAL_REQUIRED = "approval_required"
RISK_FORBIDDEN = "forbidden"


@dataclass(frozen=True)
class ToolResult:
    """Structured outcome of one tool invocation (never raw provider output)."""

    ok: bool
    content: str
    source_label: str | None = None  # e.g. a URL or dataset id, for citations
    meta: dict[str, Any] = field(default_factory=dict)


class AgentTool(Protocol):
    """Interface every tool implements; the future MCP registry hands these out."""

    name: str
    description: str
    risk_class: str

    async def __call__(self, args: dict[str, Any]) -> ToolResult: ...


class ToolRegistry:
    """Allowlist-aware tool lookup. Deliberately empty for now.

    When MCP lands, ``get_tools`` is backed by the ``mcp_tools`` table plus
    server connections; the empty result today is what keeps the Research
    Analyst's honesty requirement truthful — it reports "no tools available".
    """

    def get_tools(self, agent: str) -> list[AgentTool]:
        return []


def get_tool_registry() -> ToolRegistry:
    """Single shared registry instance for the current phase."""
    return _REGISTRY


_REGISTRY = ToolRegistry()
