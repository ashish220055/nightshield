"""Pydantic models for NightShield user profiles and /me requests/responses."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from src.shared.validators import validate_e164_phone, validate_iana_timezone


class UserPreferences(BaseModel):
    """Reminder and notification preferences for a traveller."""

    reminder_lead_seconds: int = Field(default=120, ge=30, le=900)
    preferred_channel: Literal["SMS", "EMAIL"] = "EMAIL"


class UserProfile(BaseModel):
    """Stored user profile item matching docs/database_design.md Users table."""

    user_id: str = Field(min_length=1)
    display_name: str = Field(min_length=1, max_length=100)
    email: str | None = None
    phone_e164: str | None = None
    timezone: str = "Asia/Kolkata"
    preferences: UserPreferences = Field(default_factory=UserPreferences)
    active_journey_id: str | None = None
    created_at: str
    updated_at: str


class UpdateMeRequest(BaseModel):
    """Validated request body for PATCH /api/v1/me."""

    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    phone_e164: str | None = None
    timezone: str | None = None
    preferences: UserPreferences | None = None

    @field_validator("display_name")
    @classmethod
    def check_display_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("display_name cannot be blank.")
        return trimmed

    @field_validator("phone_e164")
    @classmethod
    def check_phone(cls, value: str | None) -> str | None:
        if value is None or value.strip() == "":
            return None
        return validate_e164_phone(value)

    @field_validator("timezone")
    @classmethod
    def check_timezone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_iana_timezone(value)

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> UpdateMeRequest:
        if (
            self.display_name is None
            and "phone_e164" not in self.model_fields_set
            and self.timezone is None
            and self.preferences is None
        ):
            raise ValueError("At least one updatable field must be provided.")
        return self


class MeResponse(BaseModel):
    """Response model for GET/PATCH /api/v1/me matching docs/api_contract.md."""

    user_id: str
    display_name: str
    email: str | None = None
    phone_e164: str | None = None
    timezone: str
    preferences: UserPreferences
    active_journey_id: str | None = None
    created_at: str
    updated_at: str

    @classmethod
    def from_profile(cls, profile: UserProfile) -> MeResponse:
        return cls(**profile.model_dump())
