"""LangGraph checkpoint tables + workflows.inputs for resume.

Revision ID: 0003_checkpoint_and_inputs
Revises: 0002_llm_calls_provider_status
Create Date: Phase 1

docs/DATA_MODEL.md: the LangGraph checkpoint tables are created by the library
(``PostgresSaver.setup()``) but tracked in the same migration lineage so fresh
databases get everything in one ``alembic upgrade head``. Also adds
``workflows.inputs`` (JSONB): the original run inputs so a worker can rebuild
graph input when a job was lost before the first checkpoint was written.

(Revision id must stay ≤ 32 chars: alembic's ``alembic_version.version_num``
column is VARCHAR(32).)
"""

from collections.abc import Sequence

import sqlalchemy as sa
from psycopg import Connection

from alembic import op
from app.integrations.checkpoint import checkpoint_database_url

revision: str = "0003_checkpoint_and_inputs"
down_revision: str = "0002_llm_calls_provider_status"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # PostgresSaver.setup() FIRST: it runs CREATE INDEX CONCURRENTLY on its own
    # autocommit connection, which waits for every transaction snapshot older
    # than its start. As long as it is the first statement of this revision's
    # transaction (transaction_per_migration=True in alembic/env.py) there is
    # no snapshot to wait for; after any DDL below, CIC would deadlock against
    # this very migration's uncommitted transaction.
    with Connection.connect(checkpoint_database_url(), autocommit=True) as conn:
        from langgraph.checkpoint.postgres import PostgresSaver

        PostgresSaver(conn).setup()
    bind = op.get_bind()
    # Guarded: 0001 builds from current ORM metadata, so a fresh database may
    # already have workflows.inputs.
    if not any(col["name"] == "inputs" for col in sa.inspect(bind).get_columns("workflows")):
        op.add_column(
            "workflows",
            sa.Column("inputs", sa.JSON().with_variant(sa.dialects.postgresql.JSONB, "postgresql"),
                      nullable=False, server_default=sa.text("'{}'::jsonb")),
        )


def downgrade() -> None:
    op.drop_column("workflows", "inputs")
    # Checkpoint tables stay: dropping them would orphan nothing (no FK), and
    # dropping library tables on downgrade risks losing resumable state.
