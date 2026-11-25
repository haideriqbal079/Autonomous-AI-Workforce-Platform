"""Authentication endpoints and user administration (Phase 4).

Public: ``POST /api/auth/login`` (the only unauthenticated write endpoint).
Everything else requires a bearer token; user administration additionally
requires the ``users:manage`` permission (admin only).
"""

from __future__ import annotations

import logging
from typing import Protocol
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status

from app.api.deps import PrincipalDep, require_permission
from app.core.permissions import Permission
from app.core.security import PasswordPolicyError
from app.schemas.auth import (
    ChangePasswordRequest,
    CurrentUserRead,
    LoginRequest,
    PasswordResetRequest,
    TokenResponse,
    UserCreate,
    UserList,
    UserRead,
    UserUpdate,
)
from app.services.auth import (
    AuthenticationError,
    AuthService,
    LastAdminProtectionError,
    LoginThrottledError,
    SelfModificationError,
    UserConflictError,
    UserNotFoundError,
)
from app.services.security_audit import (
    EVENT_LOGOUT,
    security_audit,
    user_actor,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class _Identity(Protocol):
    @property
    def id(self) -> UUID: ...

    @property
    def email(self) -> str: ...

    @property
    def role(self) -> str: ...

    @property
    def is_active(self) -> bool: ...


def _current(user: _Identity) -> CurrentUserRead:
    return CurrentUserRead(id=user.id, email=user.email, role=user.role, is_active=user.is_active)


@router.post("/login", response_model=TokenResponse)
async def login(data: LoginRequest, request: Request) -> TokenResponse:
    """Exchange email + password for a signed access token."""
    client_key = request.client.host if request.client else None
    try:
        result = await AuthService().login(
            data.email, data.password, client_key=client_key
        )
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except LoginThrottledError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="too many failed login attempts; retry later",
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from exc
    return TokenResponse(
        access_token=result.access_token,
        expires_in=result.expires_in,
        user=_current(result.principal),
    )


@router.get("/me", response_model=CurrentUserRead)
async def me(principal: PrincipalDep) -> CurrentUserRead:
    return _current(principal)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(principal: PrincipalDep) -> Response:
    """Stateless logout: the client discards the token; the event is audited."""
    await security_audit.record(
        EVENT_LOGOUT, actor=user_actor(principal), payload={"email": principal.email}
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_own_password(
    data: ChangePasswordRequest, principal: PrincipalDep
) -> Response:
    """Change your own password (requires the current password)."""
    try:
        await AuthService().change_password(
            principal.id,
            current_password=data.current_password,
            new_password=data.new_password,
            actor=user_actor(principal),
        )
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)
        ) from exc
    except PasswordPolicyError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    except UserNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/users",
    response_model=UserList,
    dependencies=[Depends(require_permission(Permission.USERS_READ))],
)
async def list_users(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> UserList:
    users, total = await AuthService().list_users(limit=limit, offset=offset)
    return UserList(
        items=[UserRead.model_validate(u) for u in users],
        total=total,
    )


@router.post(
    "/users",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permission(Permission.USERS_MANAGE))],
)
async def create_user(data: UserCreate, principal: PrincipalDep) -> UserRead:
    try:
        user = await AuthService().create_user(
            email=data.email,
            password=data.password,
            role=data.role,
            actor=user_actor(principal),
            actor_id=principal.id,
        )
    except UserConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except PasswordPolicyError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    return UserRead.model_validate(user)


@router.patch(
    "/users/{user_id}",
    response_model=UserRead,
    dependencies=[Depends(require_permission(Permission.USERS_MANAGE))],
)
async def update_user(
    user_id: UUID, data: UserUpdate, principal: PrincipalDep
) -> UserRead:
    if not data.has_changes():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="provide at least one of role or is_active",
        )
    try:
        user = await AuthService().update_user(
            user_id,
            role=data.role,
            is_active=data.is_active,
            actor=user_actor(principal),
            actor_id=principal.id,
        )
    except UserNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (LastAdminProtectionError, SelfModificationError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return UserRead.model_validate(user)


@router.post(
    "/users/{user_id}/password",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_permission(Permission.USERS_MANAGE))],
)
async def reset_user_password(
    user_id: UUID, data: PasswordResetRequest, principal: PrincipalDep
) -> Response:
    try:
        await AuthService().reset_password(
            user_id,
            password=data.password,
            actor=user_actor(principal),
            actor_id=principal.id,
        )
    except UserNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PasswordPolicyError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
