"""Unit tests: config, logging redaction, app wiring. No external services."""

import logging

import pytest
from fastapi import FastAPI
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.core.logging import JsonFormatter, log_extra


def test_settings_defaults() -> None:
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.environment == "development"
    assert s.database_url.startswith("postgresql+asyncpg://")
    assert s.redis_url.startswith("redis://")
    assert s.is_production is False
    assert s.access_token_ttl_minutes > 0


def test_settings_reads_environment() -> None:
    s = Settings(  # type: ignore[call-arg]
        _env_file=None,
        environment="production",
        log_level="debug",
        jwt_secret="x" * 32,
    )
    assert s.is_production is True
    assert s.log_level == "DEBUG"


def test_production_requires_jwt_secret() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="production")  # type: ignore[call-arg]


def test_short_jwt_secret_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, jwt_secret="too-short")  # type: ignore[call-arg]


def test_bootstrap_password_requires_email() -> None:
    with pytest.raises(ValidationError):
        Settings(  # type: ignore[call-arg]
            _env_file=None, bootstrap_admin_password="long-enough-password"
        )


def test_blank_auth_env_values_are_treated_as_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET", "")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_EMAIL", "")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_PASSWORD", "")
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.jwt_secret is None
    assert s.bootstrap_admin_email is None
    assert s.bootstrap_admin_password is None


def test_get_settings_is_cached() -> None:
    assert get_settings() is get_settings()


def test_secret_keys_are_redacted() -> None:
    formatter = JsonFormatter()
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="msg",
        args=(),
        exc_info=None,
    )
    record.extra_fields = {"api_key": "sk-super-secret", "workflow_id": "abc"}  # type: ignore[attr-defined]
    out = formatter.format(record)
    assert "sk-super-secret" not in out
    assert '"api_key": "[REDACTED]"' in out
    assert '"workflow_id": "abc"' in out


def test_log_extra_wraps_fields() -> None:
    assert log_extra(a=1) == {"extra_fields": {"a": 1}}


def test_create_app_registers_routers() -> None:
    from app.main import create_app

    app: FastAPI = create_app()
    paths = set(app.openapi()["paths"])
    assert "/api/health" in paths
    assert "/api/health/ready" in paths
    assert "/api/projects" in paths
    assert "/api/auth/login" in paths
    assert "/api/auth/me" in paths
    assert "/api/auth/users" in paths
    assert app.title == get_settings().app_name
