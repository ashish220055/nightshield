"""Unit tests for ContactService verification, ownership, expiry, and replay protection."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError
from src.integrations.mocks import MockContactVerificationAdapter
from src.models.contact import CreateContactRequest, VerifyContactRequest
from src.models.user import UserProfile
from src.repositories.memory_contact_repository import InMemoryContactRepository
from src.repositories.memory_user_repository import InMemoryUserRepository
from src.services.contact_service import ContactService
from src.shared.clock import FrozenClock
from src.shared.errors import ConflictError, NotFoundError, RateLimitedError, ValidationAppError


def _make_service(
    *,
    otp: str = "482910",
    max_contacts: int = 10,
    max_attempts: int = 5,
    ttl_seconds: int = 900,
) -> tuple[
    ContactService,
    InMemoryUserRepository,
    MockContactVerificationAdapter,
    FrozenClock,
]:
    clock = FrozenClock(datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC))
    user_repo = InMemoryUserRepository()
    contact_repo = InMemoryContactRepository()
    verifier = MockContactVerificationAdapter()
    service = ContactService(
        contact_repository=contact_repo,
        user_repository=user_repo,
        verification_adapter=verifier,
        clock=clock,
        otp_generator=lambda: otp,
        max_contacts_per_user=max_contacts,
        verification_ttl_seconds=ttl_seconds,
        max_verification_attempts=max_attempts,
    )
    return service, user_repo, verifier, clock


def test_create_and_verify_contact_lifecycle_prevents_replay() -> None:
    service, _, verifier, clock = _make_service(otp="482910")

    created = service.create_contact(
        "user-1",
        CreateContactRequest(
            name="Priya",
            email="priya@example.com",
            relationship="Sister",
            notification_channels=["EMAIL"],
        ),
    )

    assert created.verification_status == "PENDING"
    assert created.verified_at is None
    assert len(verifier.challenges) == 1
    assert verifier.challenges[0].code == "482910"

    clock.advance(120)
    verified = service.verify_contact(
        "user-1",
        created.contact_id,
        VerifyContactRequest(code="482910"),
    )
    assert verified.verification_status == "VERIFIED"
    assert verified.verified_at == "2026-12-17T18:02:00Z"

    # Replaying the same OTP on an already verified contact must fail.
    with pytest.raises(ConflictError, match="already verified"):
        service.verify_contact("user-1", created.contact_id, VerifyContactRequest(code="482910"))


def test_verify_rejects_expired_challenge() -> None:
    service, _, _, clock = _make_service(otp="111222", ttl_seconds=300)
    created = service.create_contact(
        "user-1",
        CreateContactRequest(
            name="Arjun",
            phone_e164="+919876543210",
            notification_channels=["SMS"],
        ),
    )

    clock.advance(301)
    with pytest.raises(ConflictError, match="expired"):
        service.verify_contact("user-1", created.contact_id, VerifyContactRequest(code="111222"))


def test_verify_enforces_attempt_limit_and_ownership() -> None:
    service, _, _, _ = _make_service(otp="654321", max_attempts=3)
    created = service.create_contact(
        "user-1",
        CreateContactRequest(
            name="Kabir",
            email="kabir@example.com",
            notification_channels=["EMAIL"],
        ),
    )

    # Cross-user verification or deletion must be rejected as not found.
    with pytest.raises(NotFoundError):
        service.verify_contact(
            "attacker-2", created.contact_id, VerifyContactRequest(code="654321")
        )
    with pytest.raises(NotFoundError):
        service.delete_contact("attacker-2", created.contact_id)

    for _ in range(3):
        with pytest.raises(ValidationAppError, match="Invalid verification code"):
            service.verify_contact(
                "user-1", created.contact_id, VerifyContactRequest(code="000000")
            )

    with pytest.raises(RateLimitedError, match="Maximum verification attempts"):
        service.verify_contact("user-1", created.contact_id, VerifyContactRequest(code="654321"))


def test_contact_limit_and_active_journey_delete_guard() -> None:
    service, user_repo, _, clock = _make_service(otp="222333", max_contacts=2)
    user_repo.create_if_absent(
        UserProfile(
            user_id="user-1",
            display_name="Asha",
            active_journey_id="jrn-active-1",
            created_at=clock.utc_now_iso(),
            updated_at=clock.utc_now_iso(),
        )
    )

    first = service.create_contact(
        "user-1",
        CreateContactRequest(name="C1", email="c1@example.com", notification_channels=["EMAIL"]),
    )
    service.verify_contact("user-1", first.contact_id, VerifyContactRequest(code="222333"))

    second = service.create_contact(
        "user-1",
        CreateContactRequest(name="C2", email="c2@example.com", notification_channels=["EMAIL"]),
    )

    with pytest.raises(ConflictError, match="Maximum limit"):
        service.create_contact(
            "user-1",
            CreateContactRequest(
                name="C3", email="c3@example.com", notification_channels=["EMAIL"]
            ),
        )

    # Pending contact can be deleted, but sole verified contact during active journey cannot.
    service.delete_contact("user-1", second.contact_id)
    with pytest.raises(ConflictError, match="sole verified contact"):
        service.delete_contact("user-1", first.contact_id)


def test_create_contact_request_validates_channel_destinations() -> None:
    with pytest.raises(ValidationError, match="phone_e164 is required"):
        CreateContactRequest(name="NoPhone", notification_channels=["SMS"])

    with pytest.raises(ValidationError, match="email is required"):
        CreateContactRequest(name="NoEmail", notification_channels=["EMAIL"])
