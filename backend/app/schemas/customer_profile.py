"""Request and response contracts for the authenticated customer's profile."""

from __future__ import annotations

import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


class CustomerProfileRead(BaseModel):
    """Publicly safe customer profile fields; never includes credentials or role data."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    email: str | None = None
    phone: str | None = None
    email_verified_at: datetime | None = None
    phone_verified_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class CustomerProfileUpdateRequest(BaseModel):
    """Allowlist for editable customer fields.

    Email changes are handled by the separate verified email-change workflow.
    A phone can be cleared by explicitly sending ``null``; blank strings are
    rejected so accidental whitespace does not silently erase a phone number.
    """

    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(default=None, min_length=1, max_length=150)
    phone: str | None = Field(default=None, max_length=30)

    @field_validator("full_name", mode="before")
    @classmethod
    def normalize_full_name(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("Full name must be a string and cannot be null.")
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("Full name must not be blank.")
        if len(normalized) > 150:
            raise ValueError("Full name cannot exceed 150 characters.")
        return normalized

    @field_validator("phone", mode="before")
    @classmethod
    def normalize_phone(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Phone must be a string or null.")

        if len(value) > 30:
            raise ValueError("Phone cannot exceed 30 characters.")
        candidate = value.strip()
        if not candidate:
            raise ValueError("Use null to clear the phone number.")
        if not re.fullmatch(r"\+?[0-9][0-9\s().-]*", candidate):
            raise ValueError("Phone contains unsupported characters or formatting.")

        digits = "".join(character for character in candidate if character.isdigit())
        if not 7 <= len(digits) <= 15:
            raise ValueError("Phone must contain between 7 and 15 digits.")

        prefix = "+" if candidate.startswith("+") else ""
        return prefix + digits

    @model_validator(mode="after")
    def require_at_least_one_change(self) -> "CustomerProfileUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("At least one editable profile field must be supplied.")
        return self


class CustomerProfileResponse(BaseModel):
    data: CustomerProfileRead


class CustomerEmailChangeStartRequest(BaseModel):
    """Request an email change after confirming the current account password."""

    model_config = ConfigDict(extra="forbid")

    new_email: EmailStr = Field(max_length=254)
    current_password: str = Field(min_length=1, max_length=1024)


class CustomerEmailChangeVerifyRequest(BaseModel):
    """One-time verification token delivered to the requested new address."""

    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=32, max_length=512)


class CustomerEmailChangeAcceptedData(BaseModel):
    message: str


class CustomerEmailChangeAcceptedResponse(BaseModel):
    data: CustomerEmailChangeAcceptedData


class CustomerEmailChangeVerifiedData(BaseModel):
    message: str
    profile: CustomerProfileRead


class CustomerEmailChangeVerifiedResponse(BaseModel):
    data: CustomerEmailChangeVerifiedData
