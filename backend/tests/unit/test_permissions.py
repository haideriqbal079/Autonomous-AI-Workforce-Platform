"""Unit tests: the RBAC role/permission matrix and ownership rules."""

from __future__ import annotations

from uuid import UUID

from app.core.permissions import (
    ROLES,
    Permission,
    Principal,
    can_access_owned,
    has_permission,
)

OWNER = UUID("00000000-0000-0000-0000-000000000001")
OTHER = UUID("00000000-0000-0000-0000-000000000002")


def _principal(role: str) -> Principal:
    return Principal(id=OWNER, email=f"{role}@example.com", role=role)


def test_roles_include_developer() -> None:
    assert ROLES == ("admin", "manager", "developer", "viewer")


def test_admin_has_every_permission() -> None:
    for permission in Permission:
        assert has_permission("admin", permission)


def test_manager_can_decide_but_not_manage_users() -> None:
    assert has_permission("manager", Permission.APPROVALS_DECIDE)
    assert has_permission("manager", Permission.WORKFLOWS_CREATE)
    assert has_permission("manager", Permission.AUDIT_READ)
    # Managers may read the user directory but never mutate it.
    assert has_permission("manager", Permission.USERS_READ)
    assert not has_permission("manager", Permission.USERS_MANAGE)


def test_developer_builds_but_cannot_decide_or_administer() -> None:
    assert has_permission("developer", Permission.PROJECTS_WRITE)
    assert has_permission("developer", Permission.WORKFLOWS_CREATE)
    assert has_permission("developer", Permission.RESEARCH_RUN)
    assert not has_permission("developer", Permission.APPROVALS_DECIDE)
    assert not has_permission("developer", Permission.USERS_MANAGE)
    assert not has_permission("developer", Permission.ANALYTICS_RUN)


def test_viewer_is_read_only() -> None:
    for permission in (
        Permission.PROJECTS_READ,
        Permission.WORKFLOWS_READ,
        Permission.APPROVALS_READ,
        Permission.AUDIT_READ,
        Permission.ANALYTICS_READ,
    ):
        assert has_permission("viewer", permission)
    for permission in (
        Permission.PROJECTS_WRITE,
        Permission.WORKFLOWS_CREATE,
        Permission.RESEARCH_RUN,
        Permission.APPROVALS_DECIDE,
        Permission.USERS_MANAGE,
    ):
        assert not has_permission("viewer", permission)


def test_unknown_role_denies_everything() -> None:
    for permission in Permission:
        assert not has_permission("superuser", permission)


def test_principal_helpers() -> None:
    developer = _principal("developer")
    assert developer.has(Permission.PROJECTS_WRITE)
    assert not developer.sees_whole_workspace
    assert developer.can_access_owned(OWNER)
    assert not developer.can_access_owned(OTHER)
    assert not developer.can_access_owned(None)

    manager = _principal("manager")
    assert manager.sees_whole_workspace
    assert manager.can_access_owned(OTHER)

    viewer = _principal("viewer")
    assert viewer.sees_whole_workspace
    assert viewer.can_access_owned(OTHER)


def test_no_principal_is_a_trusted_in_process_caller() -> None:
    assert can_access_owned(None, OWNER)
    assert can_access_owned(None, None)
