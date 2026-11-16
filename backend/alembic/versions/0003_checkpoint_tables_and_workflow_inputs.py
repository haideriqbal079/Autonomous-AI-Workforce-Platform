"""LangGraph checkpoint tables + workflows.inputs for resume.

Revision ID: 0003_checkpoint_tables_and_workflow_inputs
Revises: 0002_llm_calls_provider_status
Create Date: Phase 1

docs/DATA_MODEL.md: the LangGraph checkpoint tables are created by the library
(``PostgresSaver.setup()``) but tracked in the same migration lineage so fresh
databases get everything in one ``alembic upgrade head``. Also adds
``workflows.inputs`` (JSONB): the original run inputs so a worker can rebuild
graph input when a job was lost before the first checkpoint was written.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from psycopg import Connection

from alembic import op
from app.integrations.checkpoint import checkpoint_database_url

revision: str = "0003_checkpoint_tables_and_workflow_inputs"
down_revision: str = "0002_llm_calls_provider_status"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "workflows",
        sa.Column("inputs", sa.JSON().with_variant(sa.dialects.postgresql.JSONB, "postgresql"),
                  nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    # Library-managed tables (checkpoints, checkpoint_writes, checkpoint_blobs,
    # checkpoint_migrations). Idempotent; setup() no-ops when they exist.
    with Connection.connect(checkpoint_database_url()) as conn:
        from langgraph.checkpoint.postgres import PostgresSaver

        PostgresSaver(conn).setup()
        conn.commit()


def downgrade() -> None:
    op.drop_column("workflows", "inputs")
    # Checkpoint tables stay: dropping them would orphan nothing (no FK), and
    # dropping library tables on downgrade risks losing resumable state.
