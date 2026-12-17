"""Add the bounded Wikipedia fetch tool to the research allowlist.

Revision ID: 0008_web_fetch_tool
Revises: 0007_datasets_observability
"""

from collections.abc import Sequence
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0008_web_fetch_tool"
down_revision: str = "0007_datasets_observability"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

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
    if not sa.inspect(bind).has_table("mcp_tools"):
        return
    existing = bind.execute(
        sa.select(_mcp_tools.c.id).where(
            _mcp_tools.c.server == "web-search",
            _mcp_tools.c.tool_name == "fetch",
        )
    ).first()
    if existing is None:
        op.bulk_insert(
            _mcp_tools,
            [
                {
                    "id": uuid4(),
                    "server": "web-search",
                    "tool_name": "fetch",
                    "allowed_agents": ["research_analyst"],
                    "risk_class": "auto",
                }
            ],
        )


def downgrade() -> None:
    op.execute(
        sa.text("DELETE FROM mcp_tools WHERE server = 'web-search' AND tool_name = 'fetch'")
    )
