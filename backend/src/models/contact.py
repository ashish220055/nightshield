"""Pydantic models for trusted contacts and verification workflows."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from src.shared.validators import OTP_PATTERN, validate_e164_phone, validate_email_address

NotificationChannel = Literal["SMS", "EMAIL", "PUSH"]
VerificationStatus = Literal["PENDING", "VERIFIED", "REVOKED"]


class TrustedContact(BaseModel):
    """Stored item matching docs/database_design.md TrustedContacts table."""

    user_id: str = Field(min_length=1)
    contact_id: str = Field(min_length=1)
    name: str = Field(min_length=1, max_length=100)
    phone_e164: str | None = None
    email: str | None = None
    relationship: str | None = Field(default=None, max_length=60)
    verification_status: VerificationStatus = "PENDING"
    verified_at: str | None = None
    linked_user_id: str | None = None
    notification_channels: list[NotificationChannel] = Field(min_length=1)
    verification_code_hash: str | None = None
    verification_expires_at_epoch: int | None = None
    verification_attempts: int = Field(default=0, ge=0)
    verification_challenge_id: str | None = None
    created_at: str
    updated_at: str


class CreateContactRequest(BaseModel):
    """Validated request body for POST /api/v1/contacts."""

    name: str = Field(min_length=1, max_length=100)
    phone_e164: str | None = None
    email: str | None = None
    relationship: str | None = Field(default=None, max_length=60)
    notification_channels: list[NotificationChannel] = Field(min_length=1, max_length=3)

    @field_validator("name")
    @classmethod
    def check_name(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Contact name cannot be blank.")
        return trimmed

    @field_validator("relationship")
    @classmethod
    def check_relationship(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        return trimmed or None

    @field_validator("phone_e164")
    @classmethod
    def check_phone(cls, value: str | None) -> str | None:
        if value is None or value.strip() == "":
            return None
        return validate_e164_phone(value)

    @field_validator("email")
    @classmethod
    def check_email(cls, value: str | None) -> str | None:
        if value is None or value.strip() == "":
            return None
        return validate_email_address(value)

    @field_validator("notification_channels")
    @classmethod
    def deduplicate_channels(cls, value: list[NotificationChannel]) -> list[NotificationChannel]:
        seen: list[NotificationChannel] = []
        for channel in value:
            if channel not in seen:
                seen.append(channel)
        return seen

    @model_validator(mode="after")
    def validate_required_destinations(self) -> CreateContactRequest:
        if "SMS" in self.notification_channels and not self.phone_e164:
            raise ValueError("phone_e164 is required when SMS notification channel is selected.")
        if (
            "EMAIL" in self.notification_channels or "PUSH" in self.notification_channels
        ) and not self.email:
            raise ValueError(
                "email is required when EMAIL or PUSH notification channel is selected."
            )
        return self


class VerifyContactRequest(BaseModel):
    """Validated request body for POST /api/v1/contacts/{id}/verify."""

    code: str

    @field_validator("code")
    @classmethod
    def check_code(cls, value: str) -> str:
        trimmed = value.strip()
        if not OTP_PATTERN.match(trimmed):
            raise ValueError("Verification code must be a 6-digit numeric code.")
        return trimmed


class ContactResponse(BaseModel):
    """Public-to-owner response allowlist (never exposes OTP hash or challenge internals)."""

    contact_id: str
    name: str
    phone_e164: str | None = None
    email: str | None = None
    relationship: str | None = None
    verification_status: VerificationStatus
    verified_at: str | None = None
    notification_channels: list[NotificationChannel]
    app_push_linked: bool = False
    created_at: str
    updated_at: str

    @classmethod
    def from_record(cls, record: TrustedContact) -> ContactResponse:
        return cls(
            contact_id=record.contact_id,
            name=record.name,
            phone_e164=record.phone_e164,
            email=record.email,
            relationship=record.relationship,
            verification_status=record.verification_status,
            verified_at=record.verified_at,
            notification_channels=record.notification_channels,
            app_push_linked=bool(record.linked_user_id),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )


class ContactListResponse(BaseModel):
    """Response model for GET /api/v1/contacts."""

    items: list[ContactResponse]


class IncomingContactInviteResponse(BaseModel):
    """Allowlisted incoming trusted-contact invite addressed to the caller's verified email."""

    owner_user_id: str
    contact_id: str
    traveller_display_name: str
    relationship: str | None = None
    verification_status: VerificationStatus
    notification_channels: list[NotificationChannel]
    app_push_linked: bool = False
    created_at: str

    @classmethod
    def from_record(
        cls,
        record: TrustedContact,
        *,
        traveller_display_name: str,
    ) -> IncomingContactInviteResponse:
        return cls(
            owner_user_id=record.user_id,
            contact_id=record.contact_id,
            traveller_display_name=traveller_display_name,
            relationship=record.relationship,
            verification_status=record.verification_status,
            notification_channels=record.notification_channels,
            app_push_linked=bool(record.linked_user_id),
            created_at=record.created_at,
        )


class IncomingContactInviteListResponse(BaseModel):
    """Response model for GET /api/v1/contacts/invites."""

    items: list[IncomingContactInviteResponse]
