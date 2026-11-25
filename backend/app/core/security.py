"""Authentication primitives: password hashing and signed access tokens.

Deliberately dependency-free (stdlib only) so the auth boundary has no supply
chain of its own:

- Passwords are hashed with **scrypt** (memory-hard, per-user random salt,
  constant-time verification). The encoded form is self-describing so the
  parameters can be raised later without invalidating existing hashes:
  ``scrypt$N$r$p$<salt-b64>$<hash-b64>``.
- Access tokens are **HS256 JWTs** (compact, signed with the platform secret).
  Validation rejects any other algorithm (including ``none``), checks the
  signature in constant time, and enforces ``exp``/``iat``/issuer.

Secrets are never logged. ``get_jwt_secret`` refuses to run production without
a configured ``JWT_SECRET`` and falls back to a per-process ephemeral secret in
development only (tokens become invalid on restart — documented in
``docs/ARCHITECTURE.md``).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
from dataclasses import dataclass
from typing import Any

from app.core.config import Settings, get_settings
from app.core.logging import log_extra

logger = logging.getLogger(__name__)

JWT_ALGORITHM = "HS256"
TOKEN_TYPE_ACCESS = "access"
MIN_JWT_SECRET_LENGTH = 32
MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 1024

# scrypt cost parameters (OWASP-recommended interactive range). Stored in the
# hash so raising them later stays backward compatible.
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32
_SCRYPT_SALT_BYTES = 16
# scrypt needs roughly 128 * N * r bytes; give it a little headroom.
_SCRYPT_MAXMEM = 128 * _SCRYPT_N * _SCRYPT_R * 2

_ALLOWED_CLOCK_SKEW_SECONDS = 30


class SecurityConfigurationError(RuntimeError):
    """Authentication is misconfigured (missing/invalid secret)."""


class PasswordPolicyError(ValueError):
    """A password does not meet the platform's minimum policy."""


class TokenError(Exception):
    """Base class for token validation failures."""


class TokenExpiredError(TokenError):
    """The token's ``exp`` claim is in the past."""


class InvalidTokenError(TokenError):
    """The token is malformed, tampered with, or uses an unsupported algorithm."""


# ---------------------------------------------------------------------------
# Password hashing
# ---------------------------------------------------------------------------


def hash_password(password: str, *, min_length: int = MIN_PASSWORD_LENGTH) -> str:
    """Hash a password with scrypt and a fresh random salt.

    Raises :class:`PasswordPolicyError` for empty/too-short/oversized input;
    the policy is enforced here so every caller (API, CLI, bootstrap) shares it.
    """
    _check_password_policy(password, min_length=min_length)
    salt = secrets.token_bytes(_SCRYPT_SALT_BYTES)
    digest = _scrypt(password, salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P)
    return "$".join(
        (
            "scrypt",
            str(_SCRYPT_N),
            str(_SCRYPT_R),
            str(_SCRYPT_P),
            _b64encode(salt),
            _b64encode(digest),
        )
    )


def verify_password(password: str, encoded: str | None) -> bool:
    """Constant-time verification of a password against an encoded hash.

    Returns ``False`` (never raises) for missing/malformed hashes so callers can
    use the same path for unknown users and wrong passwords.
    """
    if not encoded:
        return False
    try:
        scheme, raw_n, raw_r, raw_p, raw_salt, raw_digest = encoded.split("$")
        if scheme != "scrypt":
            return False
        n, r, p = int(raw_n), int(raw_r), int(raw_p)
        if n <= 1 or r <= 0 or p <= 0:
            return False
        salt = _b64decode(raw_salt)
        expected = _b64decode(raw_digest)
    except (ValueError, TypeError):
        return False
    if len(expected) != _SCRYPT_DKLEN:
        return False
    try:
        actual = _scrypt(password, salt, n=n, r=r, p=p)
    except (ValueError, MemoryError):
        return False
    return hmac.compare_digest(actual, expected)


def _check_password_policy(password: str, *, min_length: int) -> None:
    if not isinstance(password, str) or not password:
        raise PasswordPolicyError("password must not be empty")
    if len(password) < min_length:
        raise PasswordPolicyError(f"password must be at least {min_length} characters")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise PasswordPolicyError(
            f"password must be at most {MAX_PASSWORD_LENGTH} characters"
        )
    if password.strip() != password:
        raise PasswordPolicyError("password must not start or end with whitespace")


def _scrypt(password: str, salt: bytes, *, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=_SCRYPT_DKLEN,
        maxmem=_SCRYPT_MAXMEM,
    )


# A real hash of a random throwaway password: verifying against it keeps the
# "unknown user" login path as expensive as a wrong-password path (no user
# enumeration by timing). Computed lazily so importing the module stays cheap.
_DUMMY_PASSWORD_HASH: str | None = None


def _dummy_password_hash() -> str:
    global _DUMMY_PASSWORD_HASH
    if _DUMMY_PASSWORD_HASH is None:
        _DUMMY_PASSWORD_HASH = hash_password(secrets.token_urlsafe(32))
    return _DUMMY_PASSWORD_HASH


def burn_password_check(password: str) -> None:
    """Run one scrypt verification to equalize unknown-user login timing."""
    verify_password(password, _dummy_password_hash())


# ---------------------------------------------------------------------------
# Access tokens (HS256 JWT)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TokenClaims:
    """Validated claims of one access token."""

    subject: str
    role: str
    token_type: str
    issued_at: int
    expires_at: int
    token_id: str
    email: str | None = None

    @property
    def expires_in(self) -> int:
        return max(self.expires_at - int(time.time()), 0)


def create_access_token(
    *,
    subject: str,
    role: str,
    secret: str,
    ttl_minutes: int,
    email: str | None = None,
    issuer: str = "ai-workforce-platform",
    now: int | None = None,
) -> tuple[str, int]:
    """Issue one HS256 access token. Returns ``(token, expires_at_epoch)``."""
    if not subject:
        raise ValueError("token subject must not be empty")
    issued_at = int(now if now is not None else time.time())
    expires_at = issued_at + max(int(ttl_minutes), 1) * 60
    header = {"alg": JWT_ALGORITHM, "typ": "JWT"}
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "type": TOKEN_TYPE_ACCESS,
        "iat": issued_at,
        "exp": expires_at,
        "iss": issuer,
        "jti": secrets.token_urlsafe(16),
    }
    if email:
        payload["email"] = email
    signing_input = f"{_json_segment(header)}.{_json_segment(payload)}"
    signature = hmac.new(
        secret.encode("utf-8"), signing_input.encode("ascii"), hashlib.sha256
    ).digest()
    return f"{signing_input}.{_b64encode(signature)}", expires_at


def decode_token(
    token: str,
    *,
    secret: str,
    issuer: str = "ai-workforce-platform",
    now: int | None = None,
) -> TokenClaims:
    """Validate a token and return its claims.

    Raises :class:`TokenExpiredError` for expired tokens and
    :class:`InvalidTokenError` for anything else (bad structure, bad signature,
    wrong algorithm, wrong issuer, missing claims).
    """
    try:
        header_segment, payload_segment, signature_segment = token.split(".")
    except (AttributeError, ValueError):
        raise InvalidTokenError("malformed token") from None

    try:
        header = json.loads(_b64decode(header_segment))
        payload = json.loads(_b64decode(payload_segment))
        signature = _b64decode(signature_segment)
    except (ValueError, TypeError, UnicodeDecodeError):
        raise InvalidTokenError("token segments are not valid base64url JSON") from None
    if not isinstance(header, dict) or not isinstance(payload, dict):
        raise InvalidTokenError("token header/payload must be JSON objects")

    if header.get("alg") != JWT_ALGORITHM:
        # Explicitly reject "none" and algorithm-confusion attempts.
        raise InvalidTokenError("unsupported token algorithm")

    signing_input = f"{header_segment}.{payload_segment}".encode("ascii")
    expected = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    if not hmac.compare_digest(signature, expected):
        raise InvalidTokenError("invalid token signature")

    current = int(now if now is not None else time.time())
    expires_at = payload.get("exp")
    issued_at = payload.get("iat")
    if not isinstance(expires_at, int) or not isinstance(issued_at, int):
        raise InvalidTokenError("token is missing numeric iat/exp claims")
    if expires_at < current - _ALLOWED_CLOCK_SKEW_SECONDS:
        raise TokenExpiredError("token has expired")
    if issued_at > current + _ALLOWED_CLOCK_SKEW_SECONDS:
        raise InvalidTokenError("token was issued in the future")
    if payload.get("iss") != issuer:
        raise InvalidTokenError("unexpected token issuer")
    if payload.get("type") != TOKEN_TYPE_ACCESS:
        raise InvalidTokenError("unsupported token type")

    subject = payload.get("sub")
    role = payload.get("role")
    token_id = payload.get("jti")
    if not isinstance(subject, str) or not subject:
        raise InvalidTokenError("token is missing a subject")
    if not isinstance(role, str) or not role:
        raise InvalidTokenError("token is missing a role")
    if not isinstance(token_id, str) or not token_id:
        raise InvalidTokenError("token is missing an id")

    email = payload.get("email")
    return TokenClaims(
        subject=subject,
        role=role,
        token_type=TOKEN_TYPE_ACCESS,
        issued_at=issued_at,
        expires_at=expires_at,
        token_id=token_id,
        email=email if isinstance(email, str) else None,
    )


# ---------------------------------------------------------------------------
# Secret resolution
# ---------------------------------------------------------------------------

_ephemeral_secret: str | None = None


def get_jwt_secret(settings: Settings | None = None) -> str:
    """Resolve the signing secret, refusing insecure production setups.

    - configured secret: must be at least :data:`MIN_JWT_SECRET_LENGTH` chars.
    - development without a secret: one random per-process secret is generated
      (logged once). Tokens die with the process; never used in production.
    - production without a secret: :class:`SecurityConfigurationError`.
    """
    settings = settings or get_settings()
    configured = settings.jwt_secret
    if configured is not None:
        secret = configured.get_secret_value()
        if len(secret) < MIN_JWT_SECRET_LENGTH:
            raise SecurityConfigurationError(
                f"JWT_SECRET must be at least {MIN_JWT_SECRET_LENGTH} characters"
            )
        return secret
    if settings.is_production:
        raise SecurityConfigurationError(
            "JWT_SECRET must be set in production (min 32 characters)"
        )
    global _ephemeral_secret
    if _ephemeral_secret is None:
        _ephemeral_secret = secrets.token_urlsafe(48)
        logger.warning(
            "JWT_SECRET is not set; using an ephemeral development secret "
            "(all tokens become invalid when the process restarts)",
            extra=log_extra(environment=settings.environment),
        )
    return _ephemeral_secret


def reset_ephemeral_secret() -> None:
    """Test helper: forget the generated development secret."""
    global _ephemeral_secret
    _ephemeral_secret = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _json_segment(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return _b64encode(raw)


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(segment: str) -> bytes:
    padded = segment + "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))
