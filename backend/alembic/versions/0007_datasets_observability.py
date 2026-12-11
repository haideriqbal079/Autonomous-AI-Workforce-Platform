"""Phase 4: datasets table, observability linkage and the db-readonly allowlist.

Revision ID: 0007_datasets_observability
Revises: 0006_auth_user_fields
Create Date: Phase 4

Additive only:

- ``datasets``: uploaded CSV metadata (bytes live on disk under
  ``ANALYTICS_UPLOAD_DIR``); a dataset belongs to a project and is attached to
  exactly one workflow at creation.
- ``llm_calls``/``tool_calls``/``audit_log`` gain ``trace_id``/``span_id``
  columns so the UI can walk a workflow trace down to each LLM/tool call
  without reading logs. Existing rows stay NULL (no invented trace ids).
- ``agent_runs.cost_usd``/``llm_calls.cost_usd`` are part of the Phase 1 model
  but may be missing on databases created before pricing landed; add them
  guarded.
- Seed ``db-readonly`` allowlist rows for the Data Analyst (SELECT/WITH only;
  the server itself also enforces read-only mode).

Like 0002-0006 every DDL step is guarded: 0001 builds from current ORM
metadata, so a fresh database may already carry the table/columns.
"""

from collections.abc import Sequence
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0007_datasets_observability"
down_revision: str = "0006_auth_user_fields"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TRACE_COLUMNS = (
    ("trace_id", sa.String(32)),
    ("span_id", sa.String(16)),
    ("parent_span_id", sa.String(16)),
)

_SEED = (
    ("db-readonly", "list_tables", ["data_analyst"], "auto"),
    ("db-readonly", "sample_table", ["data_analyst"], "auto"),
    ("db-readonly", "query", ["data_analyst"], "auto"),
)


def _columns(bind: sa.engine.Connection, table: str) -> set[str]:
    return {column["name"] for column in sa.inspect(bind).get_columns(table)}


def _indexes(bind: sa.engine.Connection, table: str) -> set[str]:
    return {index["name"] for index in sa.inspect(bind).get_indexes(table)}


def _add_trace_columns(bind: sa.engine.Connection, table: str) -> None:
    existing = _columns(bind, table)
    indexes = _indexes(bind, table)
    for name, column_type in _TRACE_COLUMNS:
        if name not in existing:
            op.add_column(table, sa.Column(name, column_type, nullable=True))
    index_name = f"ix_{table}_trace_id"
    if index_name not in indexes:
        op.create_index(index_name, table, ["trace_id"])


def _create_datasets(bind: sa.engine.Connection) -> None:
    if sa.inspect(bind).has_table("datasets"):
        return
    op.create_table(
        "datasets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "workflow_id",
            sa.Uuid(),
            sa.ForeignKey("workflows.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column(
            "content_type", sa.String(100), nullable=False, server_default="text/csv"
        ),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=True),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("storage_path", sa.Text(), nullable=False),
        sa.Column(
            "uploaded_by",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("workflow_id", "name", name="uq_datasets_workflow_name"),
    )
    op.create_index("ix_datasets_project_id", "datasets", ["project_id"])
    op.create_index("ix_datasets_workflow_id", "datasets", ["workflow_id"])
    op.create_index("ix_datasets_uploaded_by", "datasets", ["uploaded_by"])


def upgrade() -> None:
    bind = op.get_bind()
    _create_datasets(bind)

    for table in ("llm_calls", "tool_calls", "audit_log"):
        _add_trace_columns(bind, table)

    # Cost columns predate Phase 4 in the ORM but not necessarily in every
    # database; add them only when absent.
    if "cost_usd" not in _columns(bind, "llm_calls"):
        op.add_column("llm_calls", sa.Column("cost_usd", sa.Numeric(12, 6), nullable=True))
    if "cost_usd" not in _columns(bind, "agent_runs"):
        op.add_column("agent_runs", sa.Column("cost_usd", sa.Numeric(12, 6), nullable=True))

    if not sa.inspect(bind).has_table("mcp_tools"):
        return
    mcp_tools = sa.table(
        "mcp_tools",
        sa.column("id", sa.Uuid()),
        sa.column("server", sa.String()),
        sa.column("tool_name", sa.String()),
        sa.column("allowed_agents", postgresql.ARRAY(sa.String())),
        sa.column("risk_class", sa.String()),
    )
    existing = {
        (row.server, row.tool_name)
        for row in bind.execute(sa.select(mcp_tools.c.server, mcp_tools.c.tool_name))
    }
    rows = [
        {
            "id": uuid4(),
            "server": server,
            "tool_name": tool,
            "allowed_agents": agents,
            "risk_class": risk,
        }
        for server, tool, agents, risk in _SEED
        if (server, tool) not in existing
    ]
    if rows:
        op.bulk_insert(mcp_tools, rows)


def downgrade() -> None:
    bind = op.get_bind()
    for server, tool, _agents, _risk in _SEED:
        bind.execute(
            sa.text("DELETE FROM mcp_tools WHERE server = :server AND tool_name = :tool"),
            {"server": server, "tool": tool},
        )
    for table in ("llm_calls", "tool_calls", "audit_log"):
        index_name = f"ix_{table}_trace_id"
        if index_name in _indexes(bind, table):
            op.drop_index(index_name, table_name=table)
        existing = _columns(bind, table)
        for name, _type in reversed(_TRACE_COLUMNS):
            if name in existing:
                op.drop_column(table, name)
    if "cost_usd" in _columns(bind, "agent_runs"):
        op.drop_column("agent_runs", "cost_usd")
    if "cost_usd" in _columns(bind, "llm_calls"):
        op.drop_column("llm_calls", "cost_usd")
    if sa.inspect(bind).has_table("datasets"):
        op.drop_table("datasets")
