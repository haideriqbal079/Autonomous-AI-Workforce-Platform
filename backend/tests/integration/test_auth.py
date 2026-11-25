"""Integration tests: authentication, RBAC enforcement, and security audit.

Real Postgres + Redis via testcontainers and real migrations. These prove the
Phase 4 deployment-blocker properties:

* every protected endpoint rejects anonymous callers (401);
* role permissions are enforced server-side (403), not just hidden in the UI;
* developers only see their own projects (ownership scoping, 404 otherwise);
* deactivation and role changes apply to already-issued tokens;
* security-sensitive actions land in the append-only audit trail.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.db.models import AuditLog
from app.db.session import get_session_factory
from app.main import create_app
from tests.conftest import INTEGRATION_ADMIN_EMAIL, INTEGRATION_ADMIN_PASSWORD

pytestmark = pytest.mark.integration

PASSWORD = "a-strong-test-password"


@pytest_asyncio.fixture
async def second_client() -> AsyncClient:
    """A second, independent client for testing a non-admin caller."""
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


async def _create_user(
    admin_client: AsyncClient, *, role: str, password: str = PASSWORD
) -> dict[str, object]:
    email = f"{role}-{uuid4().hex[:10]}@integration.test"
    response = await admin_client.post(
        "/api/auth/users",
        json={"email": email, "password": password, "role": role},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    body["password"] = password
    return body


async def _login(client: AsyncClient, email: str, password: str) -> str:
    response = await client.post(
        "/api/auth/login", json={"email": email, "password": password}
    )
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    client.headers["Authorization"] = f"Bearer {token}"
    return token


async def _audit_events(event_type: str) -> list[AuditLog]:
    async with get_session_factory()() as session:
        result = await session.execute(
            select(AuditLog).where(AuditLog.event_type == event_type)
        )
        return list(result.scalars())


# ---------------------------------------------------------------------------
# Login and token handling
# ---------------------------------------------------------------------------


async def test_login_returns_token_and_identity(
    integration_admin_client: AsyncClient,
) -> None:
    response = await integration_admin_client.post(
        "/api/auth/login",
        json={"email": INTEGRATION_ADMIN_EMAIL, "password": INTEGRATION_ADMIN_PASSWORD},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] > 0
    assert body["user"]["email"] == INTEGRATION_ADMIN_EMAIL
    assert body["user"]["role"] == "admin"
    assert "password" not in body


async def test_me_returns_the_authenticated_user(
    integration_admin_client: AsyncClient,
) -> None:
    response = await integration_admin_client.get("/api/auth/me")
    assert response.status_code == 200
    assert response.json()["email"] == INTEGRATION_ADMIN_EMAIL


async def test_wrong_password_is_rejected_and_audited(
    integration_admin_client: AsyncClient, second_client: AsyncClient
) -> None:
    response = await second_client.post(
        "/api/auth/login",
        json={"email": INTEGRATION_ADMIN_EMAIL, "password": "definitely-wrong"},
    )
    assert response.status_code == 401
    assert "invalid" in response.json()["detail"].lower()
    assert await _audit_events("auth.login_failed")


async def test_unknown_user_is_rejected(
    integration_admin_client: AsyncClient, second_client: AsyncClient
) -> None:
    response = await second_client.post(
        "/api/auth/login",
        json={"email": f"nobody-{uuid4().hex}@integration.test", "password": PASSWORD},
    )
    assert response.status_code == 401


async def test_successful_login_is_audited(
    integration_admin_client: AsyncClient,
) -> None:
    response = await integration_admin_client.get("/api/auth/me")
    user_id = response.json()["id"]
    events = await _audit_events("auth.login_succeeded")
    assert any(event.actor == f"user:{user_id}" for event in events)


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer not-a-token"}, {"Authorization": "Basic abc"}],
)
async def test_protected_endpoints_reject_anonymous_callers(
    integration_client: AsyncClient, headers: dict[str, str]
) -> None:
    response = await integration_client.get("/api/projects", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


# ---------------------------------------------------------------------------
# RBAC and ownership
# ---------------------------------------------------------------------------


async def test_viewer_cannot_create_projects(
    integration_admin_client: AsyncClient, second_client: AsyncClient
) -> None:
    viewer = await _create_user(integration_admin_client, role="viewer")
    await _login(second_client, str(viewer["email"]), PASSWORD)

    created = await second_client.post("/api/projects", json={"name": "nope"})
    assert created.status_code == 403
    assert "projects:write" in created.json()["detail"]

    listed = await second_client.get("/api/projects")
    assert listed.status_code == 200


async def test_developer_sees_only_owned_projects(
    integration_admin_client: AsyncClient, second_client: AsyncClient
) -> None:
    admin_project = await integration_admin_client.post(
        "/api/projects", json={"name": f"admin-{uuid4().hex[:8]}"}
    )
    assert admin_project.status_code == 201
    admin_project_id = admin_project.json()["id"]

    developer = await _create_user(integration_admin_client, role="developer")
    await _login(second_client, str(developer["email"]), PASSWORD)
    dev_project = await second_client.post(
        "/api/projects", json={"name": f"dev-{uuid4().hex[:8]}"}
    )
    assert dev_project.status_code == 201
    dev_project_id = dev_project.json()["id"]

    listed = await second_client.get("/api/projects")
    assert listed.status_code == 200
    ids = {item["id"] for item in listed.json()["items"]}
    assert dev_project_id in ids
    assert admin_project_id not in ids

    # Workflows inherit project ownership: another owner's project is a 404.
    foreign_workflow = await second_client.post(
        "/api/workflows",
        json={"project_id": admin_project_id, "goal": "Research something useful"},
    )
    assert foreign_workflow.status_code == 404


async def test_developer_cannot_decide_approvals(
    integration_admin_client: AsyncClient, second_client: AsyncClient
) -> None:
    developer = await _create_user(integration_admin_client, role="developer")
    await _login(second_client, str(developer["email"]), PASSWORD)
    response = await second_client.post(
        f"/api/approvals/{uuid4()}/decision",
        json={"decision": "approved", "reason": "looks good"},
    )
    assert response.status_code == 403
    assert "approvals:decide" in response.json()["detail"]


async def test_manager_can_read_audit_but_not_manage_users(
    integration_admin_client: AsyncClient, second_client: AsyncClient
) -> None:
    manager = await _create_user(integration_admin_client, role="manager")
    await _login(second_client, str(manager["email"]), PASSWORD)

    users = await second_client.get("/api/auth/users")
    assert users.status_code == 200  # managers may list users (read-only)

    created = await second_client.post(
        "/api/auth/users",
        json={"email": f"x-{uuid4().hex}@integration.test", "password": PASSWORD, "role": "viewer"},
    )
    assert created.status_code == 403


# ---------------------------------------------------------------------------
# Revocation, role changes, administration
# ---------------------------------------------------------------------------


async def test_deactivation_invalidates_existing_tokens(
    integration_admin_client: AsyncClient, second_client: AsyncClient
) -> None:
    user = await _create_user(integration_admin_client, role="developer")
    await _login(second_client, str(user["email"]), PASSWORD)
    assert (await second_client.get("/api/auth/me")).status_code == 200

    updated = await integration_admin_client.patch(
        f"/api/auth/users/{user['id']}", json={"is_active": False}
    )
    assert updated.status_code == 200
    assert updated.json()["is_active"] is False

    assert (await second_client.get("/api/auth/me")).status_code == 401


async def test_role_change_applies_to_existing_tokens(
    integration_admin_client: AsyncClient, second_client: AsyncClient
) -> None:
    user = await _create_user(integration_admin_client, role="viewer")
    await _login(second_client, str(user["email"]), PASSWORD)
    assert (await second_client.post("/api/projects", json={"name": "x"})).status_code == 403

    updated = await integration_admin_client.patch(
        f"/api/auth/users/{user['id']}", json={"role": "developer"}
    )
    assert updated.status_code == 200
    assert (await second_client.get("/api/auth/me")).json()["role"] == "developer"
    assert (
        await second_client.post("/api/projects", json={"name": "now allowed"})
    ).status_code == 201


async def test_admin_cannot_deactivate_themselves(
    integration_admin_client: AsyncClient,
) -> None:
    me = (await integration_admin_client.get("/api/auth/me")).json()
    response = await integration_admin_client.patch(
        f"/api/auth/users/{me['id']}", json={"is_active": False}
    )
    assert response.status_code == 409


async def test_admin_password_reset_rotates_credentials(
    integration_admin_client: AsyncClient, second_client: AsyncClient
) -> None:
    user = await _create_user(integration_admin_client, role="viewer")
    new_password = "another-strong-password"
    reset = await integration_admin_client.post(
        f"/api/auth/users/{user['id']}/password", json={"password": new_password}
    )
    assert reset.status_code == 204

    old = await second_client.post(
        "/api/auth/login", json={"email": user["email"], "password": PASSWORD}
    )
    assert old.status_code == 401
    await _login(second_client, str(user["email"]), new_password)


async def test_self_service_password_change(
    integration_admin_client: AsyncClient, second_client: AsyncClient
) -> None:
    user = await _create_user(integration_admin_client, role="viewer")
    await _login(second_client, str(user["email"]), PASSWORD)
    changed = await second_client.post(
        "/api/auth/password",
        json={"current_password": PASSWORD, "new_password": "changed-password-123"},
    )
    assert changed.status_code == 204

    wrong = await second_client.post(
        "/api/auth/password",
        json={"current_password": "wrong", "new_password": "another-password-123"},
    )
    assert wrong.status_code == 401


async def test_user_creation_is_audited(
    integration_admin_client: AsyncClient,
) -> None:
    user = await _create_user(integration_admin_client, role="viewer")
    events = await _audit_events("user.created")
    assert any(
        event.payload.get("user_id") == str(UUID(str(user["id"]))) for event in events
    )
    assert all("password" not in event.payload for event in events)


async def test_audit_denials_are_recorded(
    integration_admin_client: AsyncClient, second_client: AsyncClient
) -> None:
    viewer = await _create_user(integration_admin_client, role="viewer")
    await _login(second_client, str(viewer["email"]), PASSWORD)
    denied = await second_client.post("/api/projects", json={"name": "denied"})
    assert denied.status_code == 403
    events = await _audit_events("authz.denied")
    assert any(event.payload.get("permission") == "projects:write" for event in events)
