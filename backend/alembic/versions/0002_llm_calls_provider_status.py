"""llm_calls: add provider, status and error columns for per-call accounting.

Revision ID: 0002_llm_calls_provider_status
Revises: 0001_initial
Create Date: Phase 1

Additive only (no Phase 0 behavior changes). Mirrors docs/DATA_MODEL.md:
``provider`` names the LLM provider behind the gateway, ``status`` records
success/error, ``error`` carries a short failure reason (never a prompt or key).
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002_llm_calls_provider_status"
down_revision: str = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("llm_calls", sa.Column("provider", sa.String(40), nullable=True))
    op.add_column(
        "llm_calls",
        sa.Column("status", sa.String(20), nullable=False, server_default="success"),
    )
    op.add_column("llm_calls", sa.Column("error", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("llm_calls", "error")
    op.drop_column("llm_calls", "status")
    op.drop_column("llm_calls", "provider")
