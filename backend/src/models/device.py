"""Pydantic models for Android FCM device registration and push token storage."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class DeviceTokenRecord(BaseModel):
    """Stored item matching docs/database_design.md DeviceTokens table."""

    user_id: str = Field(min_length=1)
    device_id: str = Field(min_length=8, max_length=128)
    platform: Literal["ANDROID"] = "ANDROID"
    push_provider: Literal["FCM"] = "FCM"
    endpoint_arn: str = Field(min_length=1)
    token_fingerprint: str = Field(min_length=16, max_length=64)
    enabled: bool = True
    app_version: str | None = Field(default=None, max_length=32)
    created_at: str
    updated_at: str
    last_seen_at: str


class RegisterDeviceRequest(BaseModel):
    """Validated request body for POST /api/v1/me/devices."""

    device_id: str = Field(min_length=8, max_length=128)
    platform: Literal["ANDROID"] = "ANDROID"
    fcm_token: str = Field(min_length=16, max_length=4096)
    app_version: str | None = Field(default=None, max_length=32)

    @field_validator("device_id", "fcm_token")
    @classmethod
    def require_non_blank(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Field cannot be blank.")
        return trimmed

    @field_validator("app_version")
    @classmethod
    def normalize_version(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        return trimmed or None


class DeviceRegistrationResponse(BaseModel):
    """Safe API response returned after registering/refreshing an Android push device."""

    device_id: str
    platform: Literal["ANDROID"] = "ANDROID"
    enabled: bool
    updated_at: str

    @classmethod
    def from_record(cls, record: DeviceTokenRecord) -> DeviceRegistrationResponse:
        return cls(
            device_id=record.device_id,
            platform=record.platform,
            enabled=record.enabled,
            updated_at=record.updated_at,
        )


class DeleteDeviceResponse(BaseModel):
    """Response returned by DELETE /api/v1/me/devices/{deviceId}."""

    device_id: str
    deleted: bool
