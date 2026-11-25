"""Authentication and user-management API schemas (mirrored in the frontend)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.db.models import ROLES


def _validate_role(value: str) -> str:
    role = value.strip().lower()
    if role not in ROLES:
        raise ValueError(f"role must be one of {', '.join(ROLES)}")
    return role


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    # Bounded to prevent hashing absurd payloads; never logged.
    password: str = Field(min_length=1, max_length=1024)


class CurrentUserRead(BaseModel):
    """The caller's identity (``GET /api/auth/me``)."""

    id: UUID
    email: str
    role: str
    is_active: bool


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: CurrentUserRead


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    role: str
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None


class UserList(BaseModel):
    items: list[UserRead]
    total: int


class UserCreate(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=1024)
    role: str = "viewer"

    @field_validator("role")
    @classmethod
    def _role(cls, value: str) -> str:
        return _validate_role(value)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        email = value.strip().lower()
        if "@" not in email:
            raise ValueError("a valid email address is required")
        return email


class UserUpdate(BaseModel):
    """Partial update: at least one field must be present."""

    role: str | None = None
    is_active: bool | None = None

    @field_validator("role")
    @classmethod
    def _role(cls, value: str | None) -> str | None:
        return None if value is None else _validate_role(value)

    def has_changes(self) -> bool:
        return self.role is not None or self.is_active is not None


class PasswordResetRequest(BaseModel):
    password: str = Field(min_length=1, max_length=1024)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=1, max_length=1024)
