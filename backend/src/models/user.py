"""Pydantic models for NightShield user profiles and /me responses."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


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


class MeResponse(BaseModel):
    """Response model for GET /api/v1/me matching docs/api_contract.md."""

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
