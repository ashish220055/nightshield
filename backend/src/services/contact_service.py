"""Application service for trusted contact management and OTP verification."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from collections.abc import Callable
from uuid import uuid4

from src.integrations.interfaces import ContactVerificationAdapter
from src.models.contact import (
    ContactResponse,
    CreateContactRequest,
    NotificationChannel,
    TrustedContact,
    VerifyContactRequest,
)
from src.repositories.interfaces import ContactRepository, UserRepository
from src.shared.clock import Clock, SystemClock
from src.shared.errors import ConflictError, NotFoundError, RateLimitedError, ValidationAppError


def default_otp_generator() -> str:
    """Generate a cryptographically random 6-digit OTP."""
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_verification_code(contact_id: str, code: str) -> str:
    """Hash an OTP scoped to contact_id using SHA-256."""
    return hashlib.sha256(f"{contact_id}:{code}".encode()).hexdigest()


class ContactService:
    """Manage user-owned trusted contacts and verification challenges."""

    def __init__(
        self,
        *,
        contact_repository: ContactRepository,
        user_repository: UserRepository,
        verification_adapter: ContactVerificationAdapter,
        clock: Clock | None = None,
        otp_generator: Callable[[], str] = default_otp_generator,
        max_contacts_per_user: int = 10,
        verification_ttl_seconds: int = 900,
        max_verification_attempts: int = 5,
    ) -> None:
        self._contacts = contact_repository
        self._users = user_repository
        self._verifier = verification_adapter
        self._clock = clock or SystemClock()
        self._otp_generator = otp_generator
        self._max_contacts = max_contacts_per_user
        self._verification_ttl = verification_ttl_seconds
        self._max_attempts = max_verification_attempts

    def list_contacts(self, user_id: str) -> list[ContactResponse]:
        records = self._contacts.list_by_user(user_id)
        return [ContactResponse.from_record(record) for record in records]

    def create_contact(self, user_id: str, request: CreateContactRequest) -> ContactResponse:
        existing = self._contacts.list_by_user(user_id)
        if len(existing) >= self._max_contacts:
            raise ConflictError(
                f"Maximum limit of {self._max_contacts} trusted contacts reached.",
                code="CONTACT_LIMIT_REACHED",
            )

        contact_id = str(uuid4())
        otp = self._otp_generator()
        now_iso = self._clock.utc_now_iso()
        expires_at_epoch = int(self._clock.utc_now().timestamp()) + self._verification_ttl

        channel, destination = self._select_verification_destination(request)
        challenge_id = self._verifier.send_challenge(
            contact_id=contact_id,
            channel=channel,
            destination=destination,
            code=otp,
        )

        record = TrustedContact(
            user_id=user_id,
            contact_id=contact_id,
            name=request.name,
            phone_e164=request.phone_e164,
            email=request.email,
            relationship=request.relationship,
            verification_status="PENDING",
            notification_channels=request.notification_channels,
            verification_code_hash=hash_verification_code(contact_id, otp),
            verification_expires_at_epoch=expires_at_epoch,
            verification_attempts=0,
            verification_challenge_id=challenge_id,
            created_at=now_iso,
            updated_at=now_iso,
        )
        created = self._contacts.create(record)
        return ContactResponse.from_record(created)

    def verify_contact(
        self,
        user_id: str,
        contact_id: str,
        request: VerifyContactRequest,
    ) -> ContactResponse:
        contact = self._contacts.get_by_id(user_id, contact_id)
        if contact is None:
            raise NotFoundError("Trusted contact not found.")

        if contact.verification_status != "PENDING":
            raise ConflictError(
                "Trusted contact is already verified or revoked.",
                code="CONTACT_ALREADY_VERIFIED",
            )

        if contact.verification_attempts >= self._max_attempts:
            raise RateLimitedError(
                "Maximum verification attempts exceeded. Delete and re-add the contact."
            )

        now_epoch = int(self._clock.utc_now().timestamp())
        if (
            contact.verification_expires_at_epoch is None
            or now_epoch >= contact.verification_expires_at_epoch
        ):
            raise ConflictError(
                "Verification code has expired. Delete and re-add the contact.",
                code="VERIFICATION_EXPIRED",
            )

        expected_hash = contact.verification_code_hash or ""
        candidate_hash = hash_verification_code(contact_id, request.code)
        if not hmac.compare_digest(candidate_hash, expected_hash):
            self._contacts.increment_verification_attempts(
                user_id,
                contact_id,
                expected_attempts=contact.verification_attempts,
                updated_at=self._clock.utc_now_iso(),
            )
            raise ValidationAppError("Invalid verification code.")

        verified = self._contacts.mark_verified(
            user_id,
            contact_id,
            verified_at=self._clock.utc_now_iso(),
        )
        return ContactResponse.from_record(verified)

    def delete_contact(self, user_id: str, contact_id: str) -> None:
        contact = self._contacts.get_by_id(user_id, contact_id)
        if contact is None:
            raise NotFoundError("Trusted contact not found.")

        user = self._users.get_by_id(user_id)
        if (
            user is not None
            and user.active_journey_id
            and contact.verification_status == "VERIFIED"
        ):
            remaining_verified = [
                item
                for item in self._contacts.list_by_user(user_id)
                if item.verification_status == "VERIFIED" and item.contact_id != contact_id
            ]
            if not remaining_verified:
                raise ConflictError(
                    "Cannot remove the sole verified contact while a journey is active.",
                    code="ACTIVE_JOURNEY_REQUIRES_CONTACT",
                )

        self._contacts.delete(user_id, contact_id)

    @staticmethod
    def _select_verification_destination(
        request: CreateContactRequest,
    ) -> tuple[NotificationChannel, str]:
        if "EMAIL" in request.notification_channels and request.email:
            return "EMAIL", request.email
        if "SMS" in request.notification_channels and request.phone_e164:
            return "SMS", request.phone_e164
        raise ValidationAppError("A verified notification channel destination is required.")
