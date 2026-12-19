"""Application configuration loaded from environment variables."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime settings for NightShield Lambda handlers and local server."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: Literal["local", "dev", "staging", "prod"] = "local"
    service_name: str = Field(default="nightshield-api", min_length=1)
    aws_region: str = Field(default="ap-south-1", min_length=1)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    notification_provider: Literal["mock", "sns"] = "mock"
    enable_real_sms: bool = False
    email_provider: Literal["mock", "ses"] = "mock"
    ses_from_address: str = ""
    enable_dynamodb_check: bool = False

    allow_local_auth_bypass: bool = False
    dev_mock_contact_otp: str = ""
    users_table_name: str = "nightshield-local-users"
    trusted_contacts_table_name: str = "nightshield-local-trusted-contacts"
    journeys_table_name: str = "nightshield-local-journeys"
    journey_events_table_name: str = "nightshield-local-journey-events"
    checkins_table_name: str = "nightshield-local-checkins"
    outbox_table_name: str = "nightshield-local-notification-outbox"
    share_links_table_name: str = "nightshield-local-share-links"
    journey_locations_table_name: str = "nightshield-local-journey-locations"
    device_tokens_table_name: str = "nightshield-local-device-tokens"
    idempotency_table_name: str = "nightshield-local-idempotency"
    scheduler_provider: Literal["mock", "eventbridge"] = "mock"
    scheduler_group_name: str = "nightshield-local-schedules"
    scheduler_role_arn: str = ""
    reminder_lambda_arn: str = ""
    deadline_lambda_arn: str = ""
    escalation_lambda_arn: str = ""
    outbox_queue_url: str = ""
    sns_fcm_platform_app_arn: str = ""
    cognito_user_pool_id: str = ""
    cognito_client_id: str = ""

    max_contacts_per_user: int = Field(default=10, ge=1, le=50)
    verification_ttl_seconds: int = Field(default=900, ge=60, le=3600)
    max_verification_attempts: int = Field(default=5, ge=1, le=10)
    idempotency_ttl_seconds: int = Field(default=86400, ge=300, le=604800)
    max_escalation_level: int = Field(default=3, ge=1, le=5)
    max_notification_attempts: int = Field(default=3, ge=1, le=5)
    location_min_interval_seconds: int = Field(default=15, ge=5, le=300)
    location_retention_seconds: int = Field(default=86400, ge=300, le=604800)
    location_stale_seconds: int = Field(default=180, ge=30, le=3600)

    local_server_host: str = "127.0.0.1"
    local_server_port: int = Field(default=8000, ge=1024, le=65535)

    @model_validator(mode="after")
    def validate_guardrails(self) -> Settings:
        """Prevent unsafe SMS or auth settings outside intended environments."""
        if self.enable_real_sms and self.notification_provider != "sns":
            raise ValueError("ENABLE_REAL_SMS=true requires NOTIFICATION_PROVIDER=sns")
        if self.enable_real_sms and self.app_env == "local":
            raise ValueError("ENABLE_REAL_SMS cannot be enabled in local environment")
        if self.allow_local_auth_bypass and self.app_env != "local":
            raise ValueError("ALLOW_LOCAL_AUTH_BYPASS can only be enabled when APP_ENV=local")
        if self.email_provider == "ses" and not self.ses_from_address.strip():
            raise ValueError("EMAIL_PROVIDER=ses requires SES_FROM_ADDRESS")
        if self.dev_mock_contact_otp:
            if self.app_env not in ("local", "dev"):
                raise ValueError(
                    "DEV_MOCK_CONTACT_OTP can only be enabled in local or dev environments"
                )
            if self.notification_provider != "mock" or self.email_provider != "mock":
                raise ValueError(
                    "DEV_MOCK_CONTACT_OTP requires NOTIFICATION_PROVIDER=mock "
                    "and EMAIL_PROVIDER=mock"
                )
            if not re.fullmatch(r"\d{6}", self.dev_mock_contact_otp):
                raise ValueError("DEV_MOCK_CONTACT_OTP must be a 6-digit numeric string")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached runtime settings."""
    return Settings()
