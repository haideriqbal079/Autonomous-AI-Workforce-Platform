"""Seed the first MCP tool allowlist (Phase 3).

Revision ID: 0005_mcp_tools_seed
Revises: 0004_llm_calls_workflow_id
Create Date: Phase 3

Capabilities are data: these rows enable the initial servers for the agents
that use them (docs/TOOLS_AND_MCP.md). ``sandbox-exec`` is the built-in
execution boundary, allowlisted like a server but executed by ``SandboxClient``
in-process. Existing rows are left untouched (operators may tighten policies).
"""

from collections.abc import Sequence
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0005_mcp_tools_seed"
down_revision: str = "0004_llm_calls_workflow_id"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SEED = (
    ("web-search", "search", ["research_analyst"], "auto"),
    ("filesystem", "read_file", ["software_engineer", "data_analyst"], "auto"),
    ("filesystem", "list_dir", ["software_engineer", "data_analyst"], "auto"),
    (
        "filesystem",
        "write_file",
        ["software_engineer", "data_analyst"],
        "approval_required",
    ),
    (
        "builtin",
        "sandbox-exec",
        ["software_engineer", "qa_engineer", "data_analyst"],
        "approval_required",
    ),
)

_mcp_tools = sa.table(
    "mcp_tools",
    sa.column("id", sa.Uuid()),
    sa.column("server", sa.String()),
    sa.column("tool_name", sa.String()),
    sa.column("allowed_agents", postgresql.ARRAY(sa.String())),
    sa.column("risk_class", sa.String()),
)


def upgrade() -> None:
    bind = op.get_bind()
    # 0001 builds from current metadata, so the table is present on fresh DBs;
    # guard anyway for databases restored from older snapshots.
    if not sa.inspect(bind).has_table("mcp_tools"):
        return
    existing = {
        (row.server, row.tool_name)
        for row in bind.execute(sa.select(_mcp_tools.c.server, _mcp_tools.c.tool_name))
    }
    rows = [
        {
            "id": uuid4(),
            "server": server,
            "tool_name": tool,
            "allowed_agents": agents,
            "risk_class": risk,
        }
        for server, tool, agents, risk in SEED
        if (server, tool) not in existing
    ]
    if rows:
        op.bulk_insert(_mcp_tools, rows)


def downgrade() -> None:
    bind = op.get_bind()
    for server, tool, _agents, _risk in SEED:
        bind.execute(
            sa.text("DELETE FROM mcp_tools WHERE server = :server AND tool_name = :tool"),
            {"server": server, "tool": tool},
        )
