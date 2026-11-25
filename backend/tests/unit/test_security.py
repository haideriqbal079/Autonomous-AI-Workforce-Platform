"""Unit tests: password hashing, JWT access tokens, secret resolution."""

from __future__ import annotations

import base64
import json

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.core.security import (
    MIN_JWT_SECRET_LENGTH,
    InvalidTokenError,
    PasswordPolicyError,
    SecurityConfigurationError,
    TokenExpiredError,
    burn_password_check,
    create_access_token,
    decode_token,
    get_jwt_secret,
    hash_password,
    reset_ephemeral_secret,
    verify_password,
)

SECRET = "unit-test-secret-that-is-long-enough"
ISSUER = "ai-workforce-platform"


# ---------------------------------------------------------------------------
# Passwords
# ---------------------------------------------------------------------------


def test_password_hash_roundtrip() -> None:
    encoded = hash_password("correct horse battery staple")
    assert encoded.startswith("scrypt$")
    assert "correct horse" not in encoded
    assert verify_password("correct horse battery staple", encoded) is True
    assert verify_password("wrong password", encoded) is False


def test_hash_is_salted_per_call() -> None:
    first = hash_password("same-password-123")
    second = hash_password("same-password-123")
    assert first != second
    assert verify_password("same-password-123", first)
    assert verify_password("same-password-123", second)


@pytest.mark.parametrize(
    "password",
    ["", "short", "x" * 9, " padded-password", "padded-password "],
)
def test_password_policy_rejects_invalid(password: str) -> None:
    with pytest.raises(PasswordPolicyError):
        hash_password(password, min_length=10)


def test_password_policy_allows_configured_minimum() -> None:
    encoded = hash_password("abcdefghij", min_length=10)
    assert verify_password("abcdefghij", encoded)


def test_verify_rejects_missing_or_malformed_hash() -> None:
    assert verify_password("anything", None) is False
    assert verify_password("anything", "") is False
    assert verify_password("anything", "bcrypt$not-a-real-hash") is False
    assert verify_password("anything", "scrypt$x$y$z$bad$bad") is False


def test_burn_password_check_is_side_effect_free() -> None:
    burn_password_check("some-password")  # must not raise


# ---------------------------------------------------------------------------
# Tokens
# ---------------------------------------------------------------------------


def _token(
    *,
    subject: str = "11111111-1111-1111-1111-111111111111",
    role: str = "developer",
    secret: str = SECRET,
    ttl_minutes: int = 60,
    email: str | None = "dev@example.com",
    issuer: str = ISSUER,
    now: int = 1_700_000_000,
) -> str:
    token, _ = create_access_token(
        subject=subject,
        role=role,
        secret=secret,
        ttl_minutes=ttl_minutes,
        email=email,
        issuer=issuer,
        now=now,
    )
    return token


def test_token_roundtrip_claims() -> None:
    claims = decode_token(_token(), secret=SECRET, issuer=ISSUER, now=1_700_000_100)
    assert claims.subject == "11111111-1111-1111-1111-111111111111"
    assert claims.role == "developer"
    assert claims.email == "dev@example.com"
    assert claims.expires_at == 1_700_000_000 + 60 * 60
    assert claims.token_id


def test_token_rejects_tampered_payload() -> None:
    token = _token()
    header, payload_segment, signature = token.split(".")
    payload = json.loads(base64.urlsafe_b64decode(_pad(payload_segment)))
    payload["role"] = "admin"
    forged_payload = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode()
    ).rstrip(b"=").decode()
    with pytest.raises(InvalidTokenError):
        decode_token(
            f"{header}.{forged_payload}.{signature}", secret=SECRET, issuer=ISSUER
        )


def test_token_rejects_wrong_secret() -> None:
    with pytest.raises(InvalidTokenError):
        decode_token(_token(), secret=SECRET + "-other", issuer=ISSUER)


def test_token_rejects_alg_none() -> None:
    header = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode()
    payload = base64.urlsafe_b64encode(b'{"sub":"x","role":"admin"}').rstrip(b"=").decode()
    with pytest.raises(InvalidTokenError):
        decode_token(f"{header}.{payload}.", secret=SECRET, issuer=ISSUER)


def test_token_expiry_is_enforced() -> None:
    token = _token(ttl_minutes=1, now=1_000)
    with pytest.raises(TokenExpiredError):
        decode_token(token, secret=SECRET, issuer=ISSUER, now=2_000)


def test_token_rejects_wrong_issuer() -> None:
    with pytest.raises(InvalidTokenError):
        decode_token(
            _token(), secret=SECRET, issuer="some-other-issuer", now=1_700_000_100
        )


def test_token_rejects_malformed_input() -> None:
    with pytest.raises(InvalidTokenError):
        decode_token("not-a-token", secret=SECRET, issuer=ISSUER)


# ---------------------------------------------------------------------------
# Secret resolution
# ---------------------------------------------------------------------------


def test_configured_secret_is_used() -> None:
    settings = Settings(_env_file=None, jwt_secret=SECRET)  # type: ignore[call-arg]
    assert get_jwt_secret(settings) == SECRET


def test_development_generates_a_stable_ephemeral_secret() -> None:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    settings.jwt_secret = None
    reset_ephemeral_secret()
    first = get_jwt_secret(settings)
    second = get_jwt_secret(settings)
    assert first == second
    assert len(first) >= MIN_JWT_SECRET_LENGTH
    reset_ephemeral_secret()


def test_production_without_secret_refuses_to_start() -> None:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    settings.environment = "production"
    settings.jwt_secret = None
    with pytest.raises(SecurityConfigurationError):
        get_jwt_secret(settings)


def test_short_configured_secret_is_rejected() -> None:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    settings.jwt_secret = SecretStr("short")
    with pytest.raises(SecurityConfigurationError):
        get_jwt_secret(settings)


def _pad(segment: str) -> str:
    return segment + "=" * (-len(segment) % 4)
