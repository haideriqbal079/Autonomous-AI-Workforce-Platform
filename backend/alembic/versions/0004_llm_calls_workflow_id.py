"""Workflow-level LLM call attribution (Phase 2).

Revision ID: 0004_llm_calls_workflow_id
Revises: 0003_checkpoint_and_inputs
Create Date: Phase 2

The Project Manager plans BEFORE any task/agent_run exists, so its LLM calls
cannot hang off ``agent_run_id``. ``llm_calls.workflow_id`` (nullable) gives
every call a workflow-level attribution for cost accounting; existing Phase 1
rows are backfilled from their agent_run → task → workflow chain.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004_llm_calls_workflow_id"
down_revision: str = "0003_checkpoint_and_inputs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    # Guarded: 0001 builds from current ORM metadata, so a fresh database may
    # already carry workflow_id + its index.
    columns = {col["name"] for col in sa.inspect(bind).get_columns("llm_calls")}
    if "workflow_id" not in columns:
        op.add_column("llm_calls", sa.Column("workflow_id", sa.Uuid(), nullable=True))
    if "ix_llm_calls_workflow_id" not in {
        idx["name"] for idx in sa.inspect(bind).get_indexes("llm_calls")
    }:
        op.create_index("ix_llm_calls_workflow_id", "llm_calls", ["workflow_id"])
    op.execute(
        """
        UPDATE llm_calls
        SET workflow_id = t.workflow_id
        FROM agent_runs ar
        JOIN tasks t ON t.id = ar.task_id
        WHERE llm_calls.agent_run_id = ar.id
          AND llm_calls.workflow_id IS NULL
        """
    )


def downgrade() -> None:
    op.drop_index("ix_llm_calls_workflow_id", table_name="llm_calls")
    op.drop_column("llm_calls", "workflow_id")
