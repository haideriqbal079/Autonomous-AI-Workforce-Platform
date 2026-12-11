"""Role-based access control: the single source of truth for who may do what.

Roles are deliberately coarse (``admin / manager / developer / viewer``) and
permissions are fine-grained, so route guards and services ask for a capability
instead of testing role names. ``ROLE_PERMISSIONS`` is additive: a new
permission defaults to denied everywhere until it is granted explicitly.

Ownership model (docs/ARCHITECTURE.md §7):

- ``admin`` and ``manager`` see every project/workflow; only ``admin`` manages
  users. ``manager`` decides approvals and edits plans.
- ``developer`` builds: create projects/workflows/research, but only inside
  projects they own. They cannot decide approvals.
- ``viewer`` is read-only across the workspace (observability/audit access).

The role stored on the user row is authoritative; tokens carry a role claim for
convenience only and are re-validated against the database on every request.

This module is dependency-free on purpose: both the API layer (``api/deps.py``)
and the service layer import it, and it must not import either.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

ROLE_ADMIN = "admin"
ROLE_MANAGER = "manager"
ROLE_DEVELOPER = "developer"
ROLE_VIEWER = "viewer"

# Mirrors ``app.db.models.ROLES`` (kept here so the authz layer has no DB import).
ROLES: tuple[str, ...] = (ROLE_ADMIN, ROLE_MANAGER, ROLE_DEVELOPER, ROLE_VIEWER)

# Roles allowed to see resources they do not own.
WORKSPACE_READ_ROLES: frozenset[str] = frozenset({ROLE_ADMIN, ROLE_MANAGER, ROLE_VIEWER})


class Permission(StrEnum):
    """One capability. Values double as audit strings."""

    PROJECTS_READ = "projects:read"
    PROJECTS_WRITE = "projects:write"
    WORKFLOWS_READ = "workflows:read"
    WORKFLOWS_CREATE = "workflows:create"
    WORKFLOWS_RESUME = "workflows:resume"
    APPROVALS_READ = "approvals:read"
    APPROVALS_DECIDE = "approvals:decide"
    RESEARCH_RUN = "research:run"
    AGENTS_READ = "agents:read"
    ANALYTICS_READ = "analytics:read"
    ANALYTICS_RUN = "analytics:run"
    AUDIT_READ = "audit:read"
    TRACES_READ = "traces:read"
    METRICS_READ = "metrics:read"
    USERS_READ = "users:read"
    USERS_MANAGE = "users:manage"


_ALL = frozenset(Permission)

ROLE_PERMISSIONS: dict[str, frozenset[Permission]] = {
    ROLE_ADMIN: _ALL,
    ROLE_MANAGER: frozenset(
        {
            Permission.PROJECTS_READ,
            Permission.PROJECTS_WRITE,
            Permission.WORKFLOWS_READ,
            Permission.WORKFLOWS_CREATE,
            Permission.WORKFLOWS_RESUME,
            Permission.APPROVALS_READ,
            Permission.APPROVALS_DECIDE,
            Permission.RESEARCH_RUN,
            Permission.AGENTS_READ,
            Permission.ANALYTICS_READ,
            Permission.ANALYTICS_RUN,
            Permission.AUDIT_READ,
            Permission.TRACES_READ,
            Permission.METRICS_READ,
            Permission.USERS_READ,
        }
    ),
    ROLE_DEVELOPER: frozenset(
        {
            Permission.PROJECTS_READ,
            Permission.PROJECTS_WRITE,
            Permission.WORKFLOWS_READ,
            Permission.WORKFLOWS_CREATE,
            Permission.WORKFLOWS_RESUME,
            Permission.APPROVALS_READ,
            Permission.RESEARCH_RUN,
            Permission.AGENTS_READ,
            Permission.ANALYTICS_READ,
            Permission.ANALYTICS_RUN,
            Permission.AUDIT_READ,
            Permission.TRACES_READ,
            Permission.METRICS_READ,
        }
    ),
    ROLE_VIEWER: frozenset(
        {
            Permission.PROJECTS_READ,
            Permission.WORKFLOWS_READ,
            Permission.APPROVALS_READ,
            Permission.AGENTS_READ,
            Permission.ANALYTICS_READ,
            Permission.AUDIT_READ,
            Permission.TRACES_READ,
            Permission.METRICS_READ,
        }
    ),
}


@dataclass(frozen=True)
class Principal:
    """The authenticated caller, resolved from a token + the live user row."""

    id: UUID
    email: str
    role: str
    is_active: bool = True

    @property
    def is_admin(self) -> bool:
        return self.role == ROLE_ADMIN

    @property
    def sees_whole_workspace(self) -> bool:
        return self.role in WORKSPACE_READ_ROLES

    def has(self, permission: Permission) -> bool:
        return has_permission(self.role, permission)

    def can_access_owned(self, owner_id: UUID | None) -> bool:
        """May this principal read a resource owned by ``owner_id``?"""
        return can_access_owned(self, owner_id)


def has_permission(role: str, permission: Permission) -> bool:
    """Return whether ``role`` grants ``permission`` (unknown roles deny all)."""
    return permission in ROLE_PERMISSIONS.get(role, frozenset())


def can_access_owned(principal: Principal | None, owner_id: UUID | None) -> bool:
    """Ownership check shared by services.

    ``principal is None`` means a trusted in-process caller (worker/CLI) with
    no request scope and is allowed; the API always passes a principal.
    """
    if principal is None:
        return True
    if principal.sees_whole_workspace:
        return True
    return owner_id is not None and owner_id == principal.id
