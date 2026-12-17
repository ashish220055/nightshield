"""Pydantic models for journey location ingestion and consent updates."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class LocationPoint(BaseModel):
    """Stored item matching docs/database_design.md JourneyLocations table."""

    journey_id: str = Field(min_length=1)
    recorded_at_seq: str = Field(min_length=1)
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    accuracy_meters: float = Field(ge=0.0, le=10000.0)
    recorded_at: str
    received_at: str
    source: Literal["PWA", "ANDROID"] = "PWA"
    expires_at_epoch: int


class SubmitLocationRequest(BaseModel):
    """Validated request body for POST /api/v1/journeys/{id}/location."""

    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    accuracy_meters: float = Field(ge=0.0, le=10000.0)
    recorded_at: datetime
    source: Literal["PWA", "ANDROID"] = "PWA"

    @field_validator("latitude", "longitude", "accuracy_meters")
    @classmethod
    def reject_non_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Location values must be finite numbers.")
        return value

    @field_validator("recorded_at")
    @classmethod
    def require_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("recorded_at must be a timezone-aware ISO-8601 timestamp.")
        return value.astimezone(UTC)


class LocationConsentRequest(BaseModel):
    """Validated request body for PATCH /api/v1/journeys/{id}/location-consent."""

    enabled: bool


class LocationUpdateResponse(BaseModel):
    """Safe acknowledgement returned after accepting a location update."""

    accepted: bool = True
    received_at: str
    expires_at_epoch: int


class PublicLocationView(BaseModel):
    """Allowlisted location view returned on public share responses when enabled."""

    latitude: float
    longitude: float
    accuracy_meters: float
    recorded_at: str
    received_at: str
    is_stale: bool
