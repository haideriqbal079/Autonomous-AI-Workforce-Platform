"""llm_calls: add provider, status and error columns for per-call accounting.

Revision ID: 0002_llm_calls_provider_status
Revises: 0001_initial
Create Date: Phase 1

Additive only (no Phase 0 behavior changes). Mirrors docs/DATA_MODEL.md:
``provider`` names the LLM provider behind the gateway, ``status`` records
success/error, ``error`` carries a short failure reason (never a prompt or key).

Each add is guarded: 0001 builds its DDL from the current ORM metadata, so a
database migrated straight to 0001 may already carry these columns.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002_llm_calls_provider_status"
down_revision: str = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_column(bind: sa.engine.Connection, table: str, column: str) -> bool:
    return any(col["name"] == column for col in sa.inspect(bind).get_columns(table))


def upgrade() -> None:
    bind = op.get_bind()
    if not _has_column(bind, "llm_calls", "provider"):
        op.add_column("llm_calls", sa.Column("provider", sa.String(40), nullable=True))
    if not _has_column(bind, "llm_calls", "status"):
        op.add_column(
            "llm_calls",
            sa.Column("status", sa.String(20), nullable=False, server_default="success"),
        )
    if not _has_column(bind, "llm_calls", "error"):
        op.add_column("llm_calls", sa.Column("error", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("llm_calls", "error")
    op.drop_column("llm_calls", "status")
    op.drop_column("llm_calls", "provider")
