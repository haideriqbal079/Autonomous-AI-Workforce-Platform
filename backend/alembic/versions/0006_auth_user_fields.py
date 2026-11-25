"""Users: activation flag + last login, and the developer role (Phase 4).

Revision ID: 0006_auth_user_fields
Revises: 0005_mcp_tools_seed
Create Date: Phase 4

Additive only. Authentication is enforced from Phase 4 on, so user rows need:

- ``is_active`` (default true): the revocation switch. Access tokens are
  validated against the live row on every request, so deactivating a user takes
  effect immediately instead of at token expiry.
- ``last_login_at``: operational visibility for administrators.

Role values stay a validated ``String`` (no PostgreSQL enum), so adding the
``developer`` role needs no DDL; existing rows remain valid and default to
``viewer`` / their current role.

Guarded like 0002/0003/0004: 0001 builds its DDL from the current ORM metadata,
so a database migrated straight to 0001 may already carry these columns.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006_auth_user_fields"
down_revision: str = "0005_mcp_tools_seed"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _columns(bind: sa.engine.Connection) -> set[str]:
    return {col["name"] for col in sa.inspect(bind).get_columns("users")}


def upgrade() -> None:
    bind = op.get_bind()
    columns = _columns(bind)
    if "is_active" not in columns:
        op.add_column(
            "users",
            sa.Column(
                "is_active",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("true"),
            ),
        )
    if "last_login_at" not in columns:
        op.add_column(
            "users",
            sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    columns = _columns(bind)
    if "last_login_at" in columns:
        op.drop_column("users", "last_login_at")
    if "is_active" in columns:
        op.drop_column("users", "is_active")
