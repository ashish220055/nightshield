"""Unit tests for UserService profile creation, retrieval, and updates."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError
from src.models.user import UpdateMeRequest, UserPreferences
from src.repositories.memory_user_repository import InMemoryUserRepository
from src.services.user_service import UserService
from src.shared.auth import AuthenticatedUser
from src.shared.clock import FrozenClock


def test_get_or_create_me_initializes_profile_once() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC))
    repo = InMemoryUserRepository()
    service = UserService(repository=repo, clock=clock)

    auth_user = AuthenticatedUser(user_id="sub-1", email="maya@example.com")
    first = service.get_or_create_me(auth_user)

    assert first.user_id == "sub-1"
    assert first.display_name == "maya"
    assert first.email == "maya@example.com"
    assert first.timezone == "Asia/Kolkata"
    assert first.created_at == "2026-12-17T18:00:00Z"

    clock.advance(120)
    second = service.get_or_create_me(auth_user)
    assert second.created_at == "2026-12-17T18:00:00Z"
    assert second.updated_at == "2026-12-17T18:00:00Z"


def test_get_or_create_me_uses_explicit_display_name() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC))
    service = UserService(repository=InMemoryUserRepository(), clock=clock)

    profile = service.get_or_create_me(
        AuthenticatedUser(user_id="sub-2", email="a@example.com", display_name="Ananya")
    )
    assert profile.display_name == "Ananya"


def test_update_me_updates_allowed_fields_and_clears_phone() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC))
    service = UserService(repository=InMemoryUserRepository(), clock=clock)
    auth_user = AuthenticatedUser(user_id="sub-3", email="riya@example.com")

    clock.advance(60)
    updated = service.update_me(
        auth_user,
        UpdateMeRequest(
            display_name="Riya Sharma",
            phone_e164="+919876543210",
            timezone="UTC",
            preferences=UserPreferences(reminder_lead_seconds=300, preferred_channel="SMS"),
        ),
    )

    assert updated.display_name == "Riya Sharma"
    assert updated.phone_e164 == "+919876543210"
    assert updated.timezone == "UTC"
    assert updated.preferences.reminder_lead_seconds == 300
    assert updated.preferences.preferred_channel == "SMS"
    assert updated.updated_at == "2026-12-17T18:01:00Z"

    cleared = service.update_me(auth_user, UpdateMeRequest(phone_e164=None))
    assert cleared.phone_e164 is None


def test_update_me_request_rejects_invalid_phone_timezone_and_empty_patch() -> None:
    with pytest.raises(ValidationError, match="E.164"):
        UpdateMeRequest(phone_e164="9876543210")

    with pytest.raises(ValidationError, match="IANA timezone"):
        UpdateMeRequest(timezone="Mars/Olympus")

    with pytest.raises(ValidationError, match="At least one updatable field"):
        UpdateMeRequest()
