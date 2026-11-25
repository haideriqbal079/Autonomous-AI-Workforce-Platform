"""Security audit trail: append-only ``audit_log`` rows for human/authz events.

Security-sensitive actions (login outcomes, user/role changes, authorization
denials) are recorded in the same append-only ``audit_log`` table the workflow
events use, with ``workflow_id = NULL``. ``audit_log.actor`` carries a stable
label (``user:<uuid>``, ``anonymous``, ``cli``).

Two hard rules:

- **Never raise.** Auditing must not turn a successful login or a clean 403 into
  a 500; failures are logged and swallowed.
- **Never store secrets.** Payloads are caller-supplied and limited to
  identifiers, roles, and short reason text — never passwords or tokens.
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError

from app.core.logging import log_extra
from app.core.permissions import Principal
from app.db.repositories.research import ResearchRunRepository
from app.db.session import get_session_factory

logger = logging.getLogger(__name__)

# Event vocabulary (also used by the audit viewer filters).
EVENT_LOGIN_SUCCEEDED = "auth.login_succeeded"
EVENT_LOGIN_FAILED = "auth.login_failed"
EVENT_LOGIN_BLOCKED = "auth.login_blocked"
EVENT_LOGOUT = "auth.logout"
EVENT_PASSWORD_CHANGED = "auth.password_changed"
EVENT_AUTHZ_DENIED = "authz.denied"
EVENT_USER_CREATED = "user.created"
EVENT_USER_ROLE_CHANGED = "user.role_changed"
EVENT_USER_ACTIVATED = "user.activated"
EVENT_USER_DEACTIVATED = "user.deactivated"
EVENT_USER_PASSWORD_RESET = "user.password_reset"
EVENT_ADMIN_BOOTSTRAPPED = "user.admin_bootstrapped"

ANONYMOUS_ACTOR = "anonymous"


def user_actor(principal: Principal) -> str:
    return f"user:{principal.id}"


def id_actor(user_id: UUID) -> str:
    return f"user:{user_id}"


class SecurityAudit:
    """Writes security events in their own short transaction."""

    async def record(
        self,
        event_type: str,
        *,
        actor: str,
        payload: dict[str, Any] | None = None,
        workflow_id: UUID | None = None,
    ) -> None:
        try:
            async with get_session_factory()() as session:
                await ResearchRunRepository(session).append_audit(
                    workflow_id, actor, event_type, payload or {}
                )
                await session.commit()
        except (SQLAlchemyError, OSError) as exc:
            # Auditing is best-effort by design; the security decision itself
            # has already been made and must not be reversed by a log failure.
            logger.warning(
                "security audit write failed",
                extra=log_extra(event_type=event_type, error=exc.__class__.__name__),
            )


security_audit = SecurityAudit()
