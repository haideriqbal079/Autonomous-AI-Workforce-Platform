"""Shared test fixtures.

Unit tests run with no external services. Integration tests (marked
``integration``) require Docker: they start Postgres/Redis via testcontainers,
point the app's cached settings at them, and run real migrations. Without
Docker they skip, so the suite stays green on machines without Docker.
"""

from __future__ import annotations

import asyncio
import sys
from collections.abc import AsyncIterator
from uuid import UUID

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_current_principal
from app.core.config import get_settings
from app.core.permissions import Principal
from app.db.session import dispose_engine, get_session_factory, init_engine
from app.integrations.redis import close_redis, init_redis
from app.main import create_app

# Windows dev machines only: psycopg (the checkpointer's sync-driver pool runs
# in async mode) cannot use the default ProactorEventLoop. The selector loop
# supports asyncpg as well, so the whole suite runs on one policy. CI (Linux)
# is unaffected by its default selector policy.
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


def _docker_available() -> bool:
    import subprocess

    try:
        result = subprocess.run(
            ["docker", "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


@pytest.fixture(scope="session")
def docker_available() -> bool:
    return _docker_available()


@pytest_asyncio.fixture
async def client() -> AsyncIterator[AsyncClient]:
    """App client without real services; dependency checks report degraded."""
    init_engine()
    init_redis()
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    await close_redis()
    await dispose_engine()


# --------------------------------------------------------------------------
# Authenticated unit client (no database): the principal dependency is
# overridden, so route/permission wiring is exercised without a user table.
# Integration tests below authenticate for real through /api/auth/login.
# --------------------------------------------------------------------------

TEST_ADMIN = Principal(
    id=UUID("00000000-0000-0000-0000-0000000000a1"),
    email="admin@test.local",
    role="admin",
)
TEST_DEVELOPER = Principal(
    id=UUID("00000000-0000-0000-0000-0000000000d1"),
    email="developer@test.local",
    role="developer",
)
TEST_VIEWER = Principal(
    id=UUID("00000000-0000-0000-0000-0000000000e1"),
    email="viewer@test.local",
    role="viewer",
)


def app_as(principal: Principal):  # type: ignore[no-untyped-def]
    """Create the app with the auth dependency pinned to ``principal``."""
    app = create_app()
    app.dependency_overrides[get_current_principal] = lambda: principal
    return app


@pytest_asyncio.fixture
async def authenticated_client() -> AsyncIterator[AsyncClient]:
    """Admin-authenticated client with no database behind it."""
    init_engine()
    init_redis()
    app = app_as(TEST_ADMIN)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    await close_redis()
    await dispose_engine()


# --------------------------------------------------------------------------
# Integration fixtures (Postgres + Redis via testcontainers)
# --------------------------------------------------------------------------


@pytest.fixture(scope="session")
def postgres_container(docker_available: bool):  # type: ignore[no-untyped-def]
    if not docker_available:
        pytest.skip("Docker not available; skipping integration tests")
    from testcontainers.postgres import PostgresContainer

    with PostgresContainer("postgres:16-alpine") as pg:
        yield pg


@pytest.fixture(scope="session")
def redis_container(docker_available: bool):  # type: ignore[no-untyped-def]
    if not docker_available:
        pytest.skip("Docker not available; skipping integration tests")
    from testcontainers.redis import RedisContainer

    with RedisContainer("redis:7-alpine") as rc:
        yield rc


def run_migrations() -> None:
    """Run `alembic upgrade head` against the settings' current database."""
    from alembic.config import Config

    from alembic import command

    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")


@pytest_asyncio.fixture
async def integration_services(postgres_container, redis_container):  # type: ignore[no-untyped-def]
    """Point cached settings at the containers, run migrations, and manage
    engine/redis lifecycles. Shared by API tests and worker-side tests."""
    settings = get_settings()
    original = (settings.database_url, settings.redis_url)
    settings.database_url = postgres_container.get_connection_url(driver="asyncpg")
    settings.redis_url = f"redis://{redis_container.get_container_host_ip()}:{redis_container.get_exposed_port(6379)}/0"
    from app.integrations.queue import close_queue, init_queue

    try:
        init_engine()
        init_redis()
        await init_queue()
        run_migrations()
        yield
    finally:
        await close_queue()
        await close_redis()
        await dispose_engine()
        settings.database_url, settings.redis_url = original


@pytest_asyncio.fixture
async def integration_client(
    integration_services: None,
) -> AsyncIterator[AsyncClient]:
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


INTEGRATION_ADMIN_EMAIL = "admin@integration.test"
INTEGRATION_ADMIN_PASSWORD = "integration-admin-password"


@pytest_asyncio.fixture
async def integration_admin_client(integration_client: AsyncClient) -> AsyncClient:
    """A real authenticated admin: insert the row, then log in for a token."""
    from app.core.security import hash_password
    from app.db.repositories.users import UserRepository

    async with get_session_factory()() as session:
        repo = UserRepository(session)
        if await repo.get_by_email(INTEGRATION_ADMIN_EMAIL) is None:
            await repo.create(
                email=INTEGRATION_ADMIN_EMAIL,
                hashed_password=hash_password(INTEGRATION_ADMIN_PASSWORD),
                role="admin",
            )
            await session.commit()
    response = await integration_client.post(
        "/api/auth/login",
        json={"email": INTEGRATION_ADMIN_EMAIL, "password": INTEGRATION_ADMIN_PASSWORD},
    )
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    integration_client.headers["Authorization"] = f"Bearer {token}"
    return integration_client
