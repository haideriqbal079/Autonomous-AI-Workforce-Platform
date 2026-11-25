"""FastAPI authentication/authorization dependencies.

Every protected endpoint depends on either :data:`PrincipalDep` or
:func:`require_permission`. The principal is resolved from the bearer token and
then **re-read from the database**, so deactivation and role changes apply to
existing tokens immediately.

WebSocket clients cannot set an ``Authorization`` header from the browser, so
the event stream accepts ``?token=`` as well (the API request log records only
the path, never the query string).

HTTP errors:

- 401 ``WWW-Authenticate: Bearer`` for a missing/expired/invalid token or an
  inactive account (no detail that would help account enumeration).
- 403 for an authenticated caller lacking the required permission.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request, WebSocket, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import get_settings
from app.core.logging import log_extra
from app.core.permissions import Permission, Principal
from app.core.security import (
    InvalidTokenError,
    TokenClaims,
    TokenExpiredError,
    decode_token,
    get_jwt_secret,
)
from app.db.models import User
from app.db.repositories.users import UserRepository
from app.db.session import get_session_factory
from app.services.security_audit import EVENT_AUTHZ_DENIED, security_audit, user_actor

logger = logging.getLogger(__name__)

_bearer = HTTPBearer(auto_error=False, description="JWT access token")


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _decode(token: str) -> TokenClaims:
    settings = get_settings()
    try:
        return decode_token(
            token,
            secret=get_jwt_secret(settings),
            issuer=settings.jwt_issuer,
        )
    except TokenExpiredError:
        raise _unauthorized("access token has expired") from None
    except InvalidTokenError:
        raise _unauthorized("invalid access token") from None


async def _load_user(user_id: UUID) -> User | None:
    async with get_session_factory()() as session:
        return await UserRepository(session).get(user_id)


def _principal_from_user(user: User) -> Principal:
    return Principal(id=user.id, email=user.email, role=user.role, is_active=user.is_active)


async def get_current_principal(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Principal:
    """Resolve the caller from the bearer token and the live user row."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized("authentication required")
    claims = _decode(credentials.credentials)
    try:
        user_id = UUID(claims.subject)
    except ValueError:
        raise _unauthorized("invalid access token") from None
    user = await _load_user(user_id)
    if user is None or not user.is_active:
        raise _unauthorized("invalid or inactive account")
    return _principal_from_user(user)


PrincipalDep = Annotated[Principal, Depends(get_current_principal)]


def require_permission(
    permission: Permission,
) -> Callable[..., Awaitable[Principal]]:
    """Dependency factory: 403 unless the caller's role grants ``permission``."""

    async def _checker(
        request: Request,
        principal: Annotated[Principal, Depends(get_current_principal)],
    ) -> Principal:
        if not principal.has(permission):
            await security_audit.record(
                EVENT_AUTHZ_DENIED,
                actor=user_actor(principal),
                payload={
                    "permission": str(permission),
                    "role": principal.role,
                    "method": request.method,
                    "path": request.url.path,
                },
            )
            logger.info(
                "authorization denied",
                extra=log_extra(
                    user_id=str(principal.id),
                    role=principal.role,
                    permission=str(permission),
                    path=request.url.path,
                ),
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"permission denied: {permission}",
            )
        return principal

    return _checker


async def authenticate_websocket(websocket: WebSocket) -> Principal | None:
    """Authenticate a WebSocket connection via ``?token=`` or a bearer header.

    Returns ``None`` for any failure; the caller closes the socket with 4401.
    """
    token = websocket.query_params.get("token")
    if not token:
        header = websocket.headers.get("authorization", "")
        if header.lower().startswith("bearer "):
            token = header[7:].strip()
    if not token:
        return None
    try:
        claims = _decode(token)
    except HTTPException:
        return None
    try:
        user_id = UUID(claims.subject)
    except ValueError:
        return None
    user = await _load_user(user_id)
    if user is None or not user.is_active:
        return None
    return _principal_from_user(user)
