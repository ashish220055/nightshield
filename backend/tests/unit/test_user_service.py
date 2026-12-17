"""Unit tests for UserService profile creation and retrieval."""

from __future__ import annotations

from datetime import UTC, datetime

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
