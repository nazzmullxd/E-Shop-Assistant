"""Contracts for Super Admin staff-account administration."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.schemas.catalog import PaginationMeta
from app.security.passwords import PasswordManager

StaffRole = Literal["support", "inventory", "manager", "super_admin"]


class StaffCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=1, max_length=150)
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{2,63}$")
    email: EmailStr
    phone: str | None = Field(default=None, max_length=30)
    role: StaffRole

    @field_validator("full_name")
    @classmethod
    def normalize_full_name(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("Full name must not be blank.")
        return normalized

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not normalized:
            raise ValueError("Username must not be blank.")
        return normalized

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None


class StaffRoleUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: StaffRole


class StaffStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: bool


class StaffInvitationAcceptRequest(BaseModel):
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
    def passwords_must_match(self) -> "StaffInvitationAcceptRequest":
        if self.new_password != self.confirm_password:
            raise ValueError("Password confirmation does not match.")
        return self


class StaffMemberRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    username: str | None = None
    email: str | None = None
    phone: str | None = None
    role: StaffRole
    is_active: bool
    email_verified_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class StaffPaginationMeta(PaginationMeta):
    pass


class StaffListData(BaseModel):
    items: list[StaffMemberRead]
    pagination: StaffPaginationMeta


class StaffListResponse(BaseModel):
    data: StaffListData


class StaffMutationData(BaseModel):
    staff: StaffMemberRead
    message: str


class StaffMutationResponse(BaseModel):
    data: StaffMutationData


class StaffInvitationData(BaseModel):
    staff: StaffMemberRead
    message: str


class StaffInvitationResponse(BaseModel):
    data: StaffInvitationData


class StaffInvitationAcceptedData(BaseModel):
    message: str


class StaffInvitationAcceptedResponse(BaseModel):
    data: StaffInvitationAcceptedData
