"""Alembic environment (async).

The database URL always comes from app settings (env vars) — never from
alembic.ini — so CI and containers can point it at any database.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context
from app.core.config import get_settings
from app.db import models  # noqa: F401  # imported so metadata is fully populated
from app.db.base import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Alembic stores options in ConfigParser, where ``%`` starts interpolation.
# URL-encoded credentials commonly contain percent escapes (for example ``%2B``);
# escape those for ConfigParser so SQLAlchemy receives the original URL.
config.set_main_option("sqlalchemy.url", get_settings().database_url.replace("%", "%%"))
target_metadata = Base.metadata

# LangGraph owns these checkpoint tables and migration versions. They are
# created by its saver (also called from revision 0003), not by ORM metadata.
_LANGGRAPH_TABLES = {
    "checkpoints",
    "checkpoint_blobs",
    "checkpoint_writes",
    "checkpoint_migrations",
}


def include_object(object_, name, type_, reflected, compare_to):
    if type_ == "table" and name in _LANGGRAPH_TABLES:
        return False
    return True


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    # transaction_per_migration: each revision commits on its own. Migration
    # 0003 opens a second (psycopg) connection whose CREATE INDEX CONCURRENTLY
    # must wait for every older snapshot — with one chain-wide transaction it
    # would deadlock against our own uncommitted statements.
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        transaction_per_migration=True,
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(run_async_migrations())  # normal CLI invocation
    else:
        # Programmatic invocation from inside a running event loop (tests call
        # alembic from async fixtures): a loop cannot be started in this
        # thread, so hop to a worker thread with one of its own. The engine
        # is created and disposed entirely within that thread/loop.
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(asyncio.run, run_async_migrations()).result()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
