"""Alembic round-trip on a dedicated database: up → down → up.

Every integration test already exercises the UP path (conftest migrates its
container once); TESTING.md's gate also names "migrations up/down". This test
proves the DOWN path on its own container so it can never disturb other
tests' schema: migration 0001 must drop the ``use_alter`` FKs before their
tables, and the guarded additive revisions (0002–0004) must leave a clean,
re-runnable chain — the second upgrade exercises the guards on both an
already-migrated (checkpoint tables kept) and a freshly created schema.
"""

from collections.abc import Iterator

import pytest
import sqlalchemy as sa
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory

from alembic import command
from app.core.config import get_settings

pytestmark = pytest.mark.integration


@pytest.fixture
def migration_db(docker_available: bool) -> Iterator[None]:
    """A dedicated Postgres container as the migration target."""
    if not docker_available:
        pytest.skip("Docker not available; skipping integration tests")
    from testcontainers.postgres import PostgresContainer

    with PostgresContainer("postgres:16-alpine") as pg:
        settings = get_settings()
        original = settings.database_url
        settings.database_url = pg.get_connection_url(driver="asyncpg")
        try:
            yield
        finally:
            settings.database_url = original


def test_migrations_down_to_base_and_up_again(migration_db: None) -> None:
    cfg = Config("alembic.ini")

    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")

    # The chain ends at its script head and the documented tables exist again
    # (checkpoint tables are library-created in 0003, not part of metadata).
    engine = sa.create_engine(
        get_settings().database_url.replace("+asyncpg", "+psycopg")
    )
    try:
        with engine.connect() as conn:
            current = MigrationContext.configure(conn).get_current_revision()
            head = ScriptDirectory.from_config(cfg).get_current_head()
            assert current == head
            tables = set(sa.inspect(conn).get_table_names())
    finally:
        engine.dispose()
    for table in ("users", "projects", "workflows", "tasks", "artifacts", "approvals"):
        assert table in tables, table
