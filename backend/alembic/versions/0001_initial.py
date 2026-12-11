"""Initial schema: all tables from docs/DATA_MODEL.md.

Revision ID: 0001_initial
Revises:
Create Date: Phase 0

Implementation note (deliberate, review before changing):
this revision builds DDL from ``Base.metadata`` (single source of truth: the
ORM models) instead of hand-copied ``op.create_table`` calls, which removes
model/migration drift for the initial snapshot. All *later* revisions must be
hand-written autogenerate-style diffs. This requires Docker on the machine
that runs it; CI exercises it via the integration suite.

The ``alembic_version`` table is managed by Alembic itself and is excluded
from metadata iteration.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.schema import CreateIndex, CreateTable

from alembic import op
from app.db import models  # noqa: F401  # imported so metadata is fully populated
from app.db.base import Base

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    metadata = Base.metadata
    for table in metadata.sorted_tables:
        bind.execute(CreateTable(table))
        for index in table.indexes:
            bind.execute(CreateIndex(index))
    # FKs marked use_alter (circular deps, e.g. workflows.plan_artifact_id) are
    # excluded from CreateTable; add them once both ends exist.
    for constraint in _use_alter_constraints(metadata):
        bind.execute(sa.schema.AddConstraint(constraint))


def _use_alter_constraints(metadata: sa.MetaData) -> list[sa.ForeignKeyConstraint]:
    return [
        constraint
        for table in metadata.sorted_tables
        for constraint in table.foreign_key_constraints
        if constraint.use_alter
    ]


def downgrade() -> None:
    bind = op.get_bind()
    # Drop in reverse dependency order; indexes drop with their tables.
    # use_alter constraints go first (they may reference either table).
    # ``if_exists`` keeps this downgrade safe when a later revision has
    # already removed objects that the current ORM metadata still declares
    # (e.g. 0007 drops ``datasets`` before this revision runs).
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())
    for constraint in _use_alter_constraints(Base.metadata):
        if constraint.table.name in existing_tables:
            bind.execute(sa.schema.DropConstraint(constraint, if_exists=True))
    for table in reversed(Base.metadata.sorted_tables):
        if table.name in existing_tables:
            bind.execute(sa.schema.DropTable(table, if_exists=True))
