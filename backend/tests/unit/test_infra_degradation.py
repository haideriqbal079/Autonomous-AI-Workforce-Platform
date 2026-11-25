"""Unit tests: infrastructure unavailability maps to 503, not 500."""

from httpx import AsyncClient


async def test_projects_requires_authentication(client: AsyncClient) -> None:
    """Protected endpoints reject anonymous callers before touching the DB."""
    resp = await client.get("/api/projects")
    assert resp.status_code == 401
    assert resp.headers["www-authenticate"] == "Bearer"


async def test_projects_returns_503_when_db_unreachable(
    authenticated_client: AsyncClient,
) -> None:
    """No Postgres behind the app: a refused connection is 503 (retryable)."""
    resp = await authenticated_client.get("/api/projects")
    assert resp.status_code == 503
    assert "temporarily unavailable" in resp.json()["detail"]
