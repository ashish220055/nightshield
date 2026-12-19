"""Unit tests for backend configuration and safety guardrails."""

from __future__ import annotations

import pytest
from pydantic import ValidationError
from src.shared.config import Settings


def test_default_settings_are_mock_first() -> None:
    settings = Settings.model_validate({})
    assert settings.app_env == "local"
    assert settings.aws_region == "ap-south-1"
    assert settings.notification_provider == "mock"
    assert settings.enable_real_sms is False


def test_rejects_real_sms_with_mock_provider() -> None:
    expected = "ENABLE_REAL_SMS=true requires NOTIFICATION_PROVIDER=sns"
    with pytest.raises(ValidationError, match=expected):
        Settings.model_validate({"notification_provider": "mock", "enable_real_sms": True})


def test_rejects_real_sms_in_local_environment() -> None:
    with pytest.raises(ValidationError, match="cannot be enabled in local environment"):
        Settings.model_validate(
            {
                "app_env": "local",
                "notification_provider": "sns",
                "enable_real_sms": True,
            }
        )


def test_rejects_dev_mock_contact_otp_outside_local_dev() -> None:
    with pytest.raises(ValidationError, match="only be enabled in local or dev"):
        Settings.model_validate(
            {
                "app_env": "prod",
                "notification_provider": "mock",
                "dev_mock_contact_otp": "123456",
            }
        )


def test_rejects_dev_mock_contact_otp_with_sns_or_invalid_digits() -> None:
    with pytest.raises(ValidationError, match="requires NOTIFICATION_PROVIDER=mock"):
        Settings.model_validate(
            {
                "app_env": "dev",
                "notification_provider": "sns",
                "dev_mock_contact_otp": "123456",
            }
        )
    with pytest.raises(ValidationError, match="6-digit numeric string"):
        Settings.model_validate(
            {
                "app_env": "dev",
                "notification_provider": "mock",
                "dev_mock_contact_otp": "abc",
            }
        )
