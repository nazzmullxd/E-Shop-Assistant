"""Authentication, registration, recovery and session API contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.schemas.catalog import PaginationMeta
from app.security.passwords import PasswordManager


class CustomerLoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1, max_length=1024)


class StaffLoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=1024)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Username must not be blank.")
        return normalized


class AuthenticatedUserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    email: str | None = None
    role: Literal["customer", "support", "inventory", "manager", "super_admin"]


class LoginData(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(gt=0)
    password_change_recommended: bool = False
    user: AuthenticatedUserRead


class LoginResponse(BaseModel):
    data: LoginData


class RefreshData(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(gt=0)
    user: AuthenticatedUserRead


class RefreshResponse(BaseModel):
    data: RefreshData


class CurrentUserResponse(BaseModel):
    """Current authenticated account returned by the protected identity route."""

    data: AuthenticatedUserRead


RoleName = Literal["customer", "support", "inventory", "manager", "super_admin"]


class CurrentPermissionsData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: RoleName
    permissions: list[str]


class CurrentPermissionsResponse(BaseModel):
    data: CurrentPermissionsData


SessionStatus = Literal["active", "revoked", "expired"]


class SessionHistoryItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    created_at: datetime
    last_used_at: datetime | None = None
    expires_at: datetime
    revoked_at: datetime | None = None
    status: SessionStatus
    is_current: bool
    browser: str
    platform: str
    device_type: Literal["desktop", "mobile", "tablet", "unknown"]
    ip_address_masked: str | None = None


class SessionPaginationMeta(PaginationMeta):
    pass


class SessionHistoryData(BaseModel):
    items: list[SessionHistoryItem]
    pagination: SessionPaginationMeta


class SessionHistoryResponse(BaseModel):
    data: SessionHistoryData


class SessionRevocationData(BaseModel):
    revoked_count: int = Field(ge=0)
    message: str


class SessionRevocationResponse(BaseModel):
    data: SessionRevocationData


class AuthenticationAuditEventRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    actor_user_id: int | None = None
    action: str
    session_id: str | None = None
    ip_address_masked: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class AuthenticationAuditPagination(PaginationMeta):
    pass


class AuthenticationAuditListData(BaseModel):
    items: list[AuthenticationAuditEventRead]
    pagination: AuthenticationAuditPagination


class AuthenticationAuditListResponse(BaseModel):
    data: AuthenticationAuditListData


class CustomerRegistrationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=1, max_length=150)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=30)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("full_name")
    @classmethod
    def normalize_full_name(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("Full name must not be blank.")
        return normalized

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None

    @field_validator("password")
    @classmethod
    def reject_whitespace_password(cls, value: str) -> str:
        PasswordManager.validate_new_password(value)
        return value


class EmailVerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=32, max_length=512)


class ResendEmailVerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr


class GenericRegistrationData(BaseModel):
    message: str


class GenericRegistrationResponse(BaseModel):
    data: GenericRegistrationData


class EmailVerificationData(BaseModel):
    message: str


class EmailVerificationResponse(BaseModel):
    data: EmailVerificationData


class ForgotPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr


class ResetPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=32, max_length=512)
    new_password: str = Field(min_length=12, max_length=128)
    confirm_password: str = Field(min_length=12, max_length=128)

    @field_validator("new_password", "confirm_password")
    @classmethod
    def validate_password_encoding(cls, value: str) -> str:
        PasswordManager.validate_new_password(value)
        return value

    @model_validator(mode="after")
    def passwords_must_match(self) -> ResetPasswordRequest:
        if self.new_password != self.confirm_password:
            raise ValueError("Password confirmation does not match.")
        return self


class PasswordRecoveryMessageData(BaseModel):
    message: str


class PasswordRecoveryMessageResponse(BaseModel):
    data: PasswordRecoveryMessageData
