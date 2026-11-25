"""Authentication and user administration.

Boundary rules (docs/REPO_STRUCTURE.md): routers are thin, this service owns the
business rules, and ``UserRepository`` owns SQL. Passwords and tokens are never
logged, returned in errors, or written to the audit trail.

Design notes:

- Login always performs one scrypt verification, even for unknown emails, so
  timing cannot be used to enumerate accounts (:func:`burn_password_check`).
- The role on the user row is authoritative. Tokens carry a role claim for
  convenience, but every request re-reads the row, which makes deactivation and
  role changes immediate.
- Login throttling is Redis-backed and degrades open: if the cache is down,
  authentication still works (availability over lockout), and the failure is
  logged for operators.
"""

from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.logging import log_extra
from app.core.permissions import Principal
from app.core.security import (
    PasswordPolicyError,
    burn_password_check,
    create_access_token,
    get_jwt_secret,
    hash_password,
    verify_password,
)
from app.db.models import ROLES, User
from app.db.repositories.users import UserRepository
from app.db.session import get_session_factory
from app.integrations.redis import get_redis
from app.services.security_audit import (
    ANONYMOUS_ACTOR,
    EVENT_ADMIN_BOOTSTRAPPED,
    EVENT_LOGIN_BLOCKED,
    EVENT_LOGIN_FAILED,
    EVENT_LOGIN_SUCCEEDED,
    EVENT_PASSWORD_CHANGED,
    EVENT_USER_ACTIVATED,
    EVENT_USER_CREATED,
    EVENT_USER_DEACTIVATED,
    EVENT_USER_PASSWORD_RESET,
    EVENT_USER_ROLE_CHANGED,
    id_actor,
    security_audit,
)

logger = logging.getLogger(__name__)


class AuthenticationError(Exception):
    """Credentials were rejected (unknown user, wrong password, disabled)."""


class LoginThrottledError(Exception):
    """Too many failed attempts for this email+client within the window."""

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__("too many failed login attempts")
        self.retry_after_seconds = retry_after_seconds


class UserConflictError(Exception):
    """The email is already registered."""


class UserNotFoundError(Exception):
    """No such user."""


class LastAdminProtectionError(Exception):
    """The operation would leave the platform with no active administrator."""


class SelfModificationError(Exception):
    """An administrator tried to lock themselves out."""


@dataclass(frozen=True)
class LoginResult:
    principal: Principal
    access_token: str
    expires_in: int


class AuthService:
    # -- login ---------------------------------------------------------------

    async def login(
        self, email: str, password: str, *, client_key: str | None = None
    ) -> LoginResult:
        normalized = email.strip().lower()
        await self._enforce_throttle(normalized, client_key)

        async with get_session_factory()() as session:
            repo = UserRepository(session)
            user = await repo.get_by_email(normalized)
            if user is None:
                burn_password_check(password)
                await self._record_failure(normalized, "unknown_user", client_key)
                raise AuthenticationError("invalid email or password")

            if user.hashed_password:
                verified = verify_password(password, user.hashed_password)
            else:
                # Accounts without a password (OIDC-only or the system sentinel)
                # cannot use password login; still pay the hashing cost.
                burn_password_check(password)
                verified = False
            if not verified:
                await self._record_failure(normalized, "bad_password", client_key)
                raise AuthenticationError("invalid email or password")

            if not user.is_active:
                await self._audit(
                    EVENT_LOGIN_BLOCKED,
                    actor=id_actor(user.id),
                    payload={"email": normalized, "reason": "inactive"},
                )
                raise AuthenticationError("this account is disabled")

            await repo.touch_login(user)
            await session.commit()
            principal = _principal_from_user(user)
            token, expires_in = self._issue_token(user)

        await self._clear_throttle(normalized, client_key)
        await self._audit(
            EVENT_LOGIN_SUCCEEDED,
            actor=id_actor(principal.id),
            payload={"email": normalized, "role": principal.role},
        )
        logger.info(
            "login succeeded",
            extra=log_extra(user_id=str(principal.id), role=principal.role),
        )
        return LoginResult(principal=principal, access_token=token, expires_in=expires_in)

    def _issue_token(self, user: User) -> tuple[str, int]:
        settings = get_settings()
        token, expires_at = create_access_token(
            subject=str(user.id),
            role=user.role,
            email=user.email,
            secret=get_jwt_secret(settings),
            ttl_minutes=settings.access_token_ttl_minutes,
            issuer=settings.jwt_issuer,
        )
        return token, max(expires_at - int(time.time()), 0)

    # -- user administration -------------------------------------------------

    async def create_user(
        self,
        *,
        email: str,
        password: str,
        role: str,
        actor: str,
        actor_id: UUID | None = None,
    ) -> User:
        settings = get_settings()
        normalized = email.strip().lower()
        if role not in ROLES:
            raise ValueError(f"role must be one of {', '.join(ROLES)}")
        hashed = hash_password(password, min_length=settings.password_min_length)
        async with get_session_factory()() as session:
            repo = UserRepository(session)
            if await repo.get_by_email(normalized) is not None:
                raise UserConflictError(f"user {normalized} already exists")
            user = await repo.create(email=normalized, hashed_password=hashed, role=role)
            await session.commit()
            user_id = user.id
        await self._audit(
            EVENT_USER_CREATED,
            actor=actor,
            payload={
                "user_id": str(user_id),
                "email": normalized,
                "role": role,
                "actor_id": str(actor_id) if actor_id else None,
            },
        )
        logger.info(
            "user created",
            extra=log_extra(user_id=str(user_id), role=role),
        )
        return user

    async def list_users(self, limit: int = 100, offset: int = 0) -> tuple[list[User], int]:
        async with get_session_factory()() as session:
            return await UserRepository(session).list(limit=limit, offset=offset)

    async def update_user(
        self,
        user_id: UUID,
        *,
        role: str | None = None,
        is_active: bool | None = None,
        actor: str,
        actor_id: UUID | None = None,
    ) -> User:
        if role is not None and role not in ROLES:
            raise ValueError(f"role must be one of {', '.join(ROLES)}")
        async with get_session_factory()() as session:
            repo = UserRepository(session)
            user = await repo.get(user_id)
            if user is None:
                raise UserNotFoundError(f"user {user_id} not found")
            if actor_id is not None and actor_id == user_id:
                if is_active is False:
                    raise SelfModificationError("administrators cannot deactivate themselves")
                if role is not None and role != user.role:
                    raise SelfModificationError("administrators cannot change their own role")

            demoting_admin = (
                user.role == "admin"
                and user.is_active
                and ((role is not None and role != "admin") or is_active is False)
            )
            if demoting_admin and await repo.count_active_admins() <= 1:
                raise LastAdminProtectionError(
                    "at least one active administrator must remain"
                )

            changed: list[str] = []
            if role is not None and role != user.role:
                previous = user.role
                await repo.set_role(user, role)
                changed.append("role")
                await self._audit(
                    EVENT_USER_ROLE_CHANGED,
                    actor=actor,
                    payload={
                        "user_id": str(user_id),
                        "email": user.email,
                        "previous_role": previous,
                        "role": role,
                        "actor_id": str(actor_id) if actor_id else None,
                    },
                )
            if is_active is not None and is_active != user.is_active:
                await repo.set_active(user, is_active)
                changed.append("is_active")
                await self._audit(
                    EVENT_USER_ACTIVATED if is_active else EVENT_USER_DEACTIVATED,
                    actor=actor,
                    payload={
                        "user_id": str(user_id),
                        "email": user.email,
                        "actor_id": str(actor_id) if actor_id else None,
                    },
                )
            await session.commit()
            logger.info(
                "user updated",
                extra=log_extra(user_id=str(user_id), fields=",".join(changed)),
            )
            return user

    async def reset_password(
        self, user_id: UUID, *, password: str, actor: str, actor_id: UUID | None = None
    ) -> None:
        settings = get_settings()
        hashed = hash_password(password, min_length=settings.password_min_length)
        async with get_session_factory()() as session:
            repo = UserRepository(session)
            user = await repo.get(user_id)
            if user is None:
                raise UserNotFoundError(f"user {user_id} not found")
            await repo.set_password(user, hashed)
            await session.commit()
            email = user.email
        await self._audit(
            EVENT_USER_PASSWORD_RESET,
            actor=actor,
            payload={
                "user_id": str(user_id),
                "email": email,
                "actor_id": str(actor_id) if actor_id else None,
            },
        )

    async def change_password(
        self,
        user_id: UUID,
        *,
        current_password: str,
        new_password: str,
        actor: str,
    ) -> None:
        settings = get_settings()
        async with get_session_factory()() as session:
            repo = UserRepository(session)
            user = await repo.get(user_id)
            if user is None:
                raise UserNotFoundError(f"user {user_id} not found")
            if not user.hashed_password or not verify_password(
                current_password, user.hashed_password
            ):
                raise AuthenticationError("current password is incorrect")
            hashed = hash_password(new_password, min_length=settings.password_min_length)
            await repo.set_password(user, hashed)
            await session.commit()
        await self._audit(
            EVENT_PASSWORD_CHANGED,
            actor=actor,
            payload={"user_id": str(user_id), "self_service": True},
        )

    # -- bootstrap -----------------------------------------------------------

    async def bootstrap_admin(self) -> UUID | None:
        """Create the configured first admin if it does not exist yet.

        Deliberately non-destructive: an existing account is never modified, so
        changing the bootstrap env cannot silently reset a password or elevate
        an existing user. Returns the new user id, or ``None`` when nothing was
        created.
        """
        settings = get_settings()
        email = settings.bootstrap_admin_email
        password = settings.bootstrap_admin_password
        if not email or password is None:
            return None
        normalized = email.strip().lower()
        hashed = hash_password(
            password.get_secret_value(), min_length=settings.password_min_length
        )
        async with get_session_factory()() as session:
            repo = UserRepository(session)
            existing = await repo.get_by_email(normalized)
            if existing is not None:
                logger.info(
                    "bootstrap admin already exists; leaving it unchanged",
                    extra=log_extra(email=normalized),
                )
                return None
            user = await repo.create(email=normalized, hashed_password=hashed, role="admin")
            await session.commit()
            user_id = user.id
        await self._audit(
            EVENT_ADMIN_BOOTSTRAPPED,
            actor="system",
            payload={"user_id": str(user_id), "email": normalized},
        )
        logger.info(
            "bootstrap administrator created",
            extra=log_extra(user_id=str(user_id), email=normalized),
        )
        return user_id

    # -- login throttling ----------------------------------------------------

    @staticmethod
    def _throttle_key(email: str, client_key: str | None) -> str:
        digest = hashlib.sha256(f"{email}|{client_key or '-'}".encode()).hexdigest()[:32]
        return f"auth:login:{digest}"

    @staticmethod
    def _ip_throttle_key(client_key: str) -> str:
        digest = hashlib.sha256(client_key.encode()).hexdigest()[:32]
        return f"auth:login-ip:{digest}"

    async def _enforce_throttle(self, email: str, client_key: str | None) -> None:
        settings = get_settings()
        try:
            redis = get_redis()
            # Per-email+client: stops targeted password guessing.
            attempts = await redis.get(self._throttle_key(email, client_key))
            if attempts is not None and int(attempts) >= settings.login_max_attempts:
                retry = await self._throttled(
                    redis, email, self._throttle_key(email, client_key)
                )
                raise retry
            # Per-client (higher cap): stops spraying many emails from one host,
            # which also bounds audit-row growth from failed logins.
            if client_key:
                ip_key = self._ip_throttle_key(client_key)
                ip_attempts = await redis.get(ip_key)
                if (
                    ip_attempts is not None
                    and int(ip_attempts) >= settings.login_max_attempts * 5
                ):
                    retry = await self._throttled(redis, email, ip_key)
                    raise retry
        except LoginThrottledError:
            raise
        except (RedisError, OSError, ValueError) as exc:
            # Fail open: a cache outage must not lock every user out.
            logger.warning(
                "login throttle unavailable; allowing attempt",
                extra=log_extra(error=exc.__class__.__name__),
            )

    async def _throttled(
        self, redis: Redis[Any], email: str, key: str
    ) -> LoginThrottledError:
        ttl = await redis.ttl(key)
        retry_after = max(int(ttl), 1)
        await self._audit(
            EVENT_LOGIN_BLOCKED,
            actor=ANONYMOUS_ACTOR,
            payload={"email": email, "reason": "throttled", "retry_after": retry_after},
        )
        return LoginThrottledError(retry_after)

    async def _record_failure(
        self, email: str, reason: str, client_key: str | None
    ) -> None:
        settings = get_settings()
        keys = [self._throttle_key(email, client_key)]
        if client_key:
            keys.append(self._ip_throttle_key(client_key))
        try:
            redis = get_redis()
            for key in keys:
                count = await redis.incr(key)
                if count == 1:
                    await redis.expire(key, settings.login_window_seconds)
        except (RedisError, OSError) as exc:
            logger.warning(
                "login throttle increment failed",
                extra=log_extra(error=exc.__class__.__name__),
            )
        await self._audit(
            EVENT_LOGIN_FAILED,
            actor=ANONYMOUS_ACTOR,
            payload={"email": email, "reason": reason},
        )
        logger.warning(
            "login failed", extra=log_extra(email=email, reason=reason)
        )

    async def _clear_throttle(self, email: str, client_key: str | None) -> None:
        try:
            await get_redis().delete(self._throttle_key(email, client_key))
        except (RedisError, OSError):
            pass

    @staticmethod
    async def _audit(event_type: str, *, actor: str, payload: dict[str, object]) -> None:
        await security_audit.record(event_type, actor=actor, payload=payload)


def _principal_from_user(user: User) -> Principal:
    return Principal(id=user.id, email=user.email, role=user.role, is_active=user.is_active)


__all__ = [
    "AuthService",
    "AuthenticationError",
    "LastAdminProtectionError",
    "LoginResult",
    "LoginThrottledError",
    "PasswordPolicyError",
    "SelfModificationError",
    "UserConflictError",
    "UserNotFoundError",
]
