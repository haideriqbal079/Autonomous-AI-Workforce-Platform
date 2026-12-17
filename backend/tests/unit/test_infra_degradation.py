"""Unit tests: infrastructure unavailability maps to 503, not 500."""

import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.db.session import dispose_engine, init_engine


async def test_projects_requires_authentication(client: AsyncClient) -> None:
    """Protected endpoints reject anonymous callers before touching the DB."""
    resp = await client.get("/api/projects")
    assert resp.status_code == 401
    assert resp.headers["www-authenticate"] == "Bearer"


async def test_projects_returns_503_when_db_unreachable(
    authenticated_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A refused Postgres connection is 503 even when local Postgres is running."""
    await dispose_engine()
    monkeypatch.setattr(
        get_settings(),
        "database_url",
        "postgresql+asyncpg://postgres:unused@127.0.0.1:1/workforce",
    )
    init_engine()
    resp = await authenticated_client.get("/api/projects")
    assert resp.status_code == 503
    assert "temporarily unavailable" in resp.json()["detail"]
