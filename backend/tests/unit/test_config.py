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
