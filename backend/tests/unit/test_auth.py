"""Unit tests for Cognito JWT claim extraction and local auth guardrails."""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError
from src.shared.auth import extract_authenticated_user
from src.shared.clock import FrozenClock
from src.shared.config import Settings
from src.shared.errors import UnauthorizedError


def _encode_local_token(claims: dict[str, object]) -> str:
    raw = json.dumps(claims).encode("utf-8")
    encoded = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    return f"local.{encoded}"


def test_extracts_cognito_jwt_claims() -> None:
    settings = Settings.model_validate({"app_env": "dev"})
    event = {
        "requestContext": {
            "authorizer": {
                "jwt": {
                    "claims": {
                        "sub": "cognito-sub-123",
                        "email": "asha@example.com",
                        "name": "Asha",
                    }
                }
            }
        }
    }

    user = extract_authenticated_user(event, settings=settings)
    assert user.user_id == "cognito-sub-123"
    assert user.email == "asha@example.com"
    assert user.display_name == "Asha"


def test_rejects_missing_claims_in_dev_environment() -> None:
    settings = Settings.model_validate({"app_env": "dev"})
    with pytest.raises(UnauthorizedError, match="Authentication required"):
        extract_authenticated_user({}, settings=settings)


def test_local_auth_bypass_cannot_be_enabled_outside_local() -> None:
    with pytest.raises(ValidationError, match="only be enabled when APP_ENV=local"):
        Settings.model_validate({"app_env": "dev", "allow_local_auth_bypass": True})


def test_local_token_succeeds_when_valid_and_rejects_expired_or_malformed() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC))
    settings = Settings.model_validate({"app_env": "local", "allow_local_auth_bypass": True})
    future_exp = int(clock.utc_now().timestamp()) + 300

    token = _encode_local_token(
        {"sub": "local-user-1", "email": "u@example.com", "exp": future_exp}
    )
    user = extract_authenticated_user(
        {"headers": {"authorization": f"Bearer {token}"}},
        settings=settings,
        clock=clock,
    )
    assert user.user_id == "local-user-1"

    clock.advance(400)
    with pytest.raises(UnauthorizedError, match="expired"):
        extract_authenticated_user(
            {"headers": {"authorization": f"Bearer {token}"}},
            settings=settings,
            clock=clock,
        )

    with pytest.raises(UnauthorizedError, match="Malformed"):
        extract_authenticated_user(
            {"headers": {"Authorization": "Bearer local.not-valid-base64!"}},
            settings=settings,
            clock=clock,
        )
