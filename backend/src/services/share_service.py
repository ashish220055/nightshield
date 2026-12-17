"""Temporary share-link creation, hashing, revocation, and allowlisted public view."""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from src.domain.journey_state_machine import JourneyStatus, is_terminal_state
from src.models.journey import JourneyEvent
from src.models.location import PublicLocationView
from src.models.share import (
    CreateShareRequest,
    CreateShareResponse,
    PublicShareResponse,
    ShareLink,
    SharePermissions,
    ShareSummaryResponse,
)
from src.repositories.interfaces import JourneyRepository, LocationRepository, ShareRepository
from src.shared.clock import Clock, SystemClock, format_utc_iso
from src.shared.errors import ConflictError, NotFoundError

_PUBLIC_STATUS_MESSAGES: dict[JourneyStatus, str] = {
    "DRAFT": "Journey is prepared and has not started yet.",
    "ACTIVE": "Journey is active and check-ins are up to date.",
    "OVERDUE": "Traveller missed a scheduled check-in. NightShield is waiting for their response.",
    "ESCALATING": (
        "Traveller has not responded to check-ins yet. Verified contacts are being notified."
    ),
    "SAFE": "Traveller confirmed safe arrival.",
    "CANCELLED": "Journey was cancelled by the traveller.",
    "EXPIRED": "Journey monitoring window has expired.",
}


def hash_share_token(raw_token: str) -> str:
    """Compute SHA-256 hex digest of a high-entropy share token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _parse_utc(iso_str: str) -> datetime:
    return datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(UTC)


class ShareService:
    """Manage expiring, revocable bearer share links and strict public responses."""

    def __init__(
        self,
        *,
        share_repository: ShareRepository,
        journey_repository: JourneyRepository,
        location_repository: LocationRepository,
        clock: Clock | None = None,
        location_stale_seconds: int = 180,
    ) -> None:
        self._shares = share_repository
        self._journeys = journey_repository
        self._locations = location_repository
        self._clock = clock or SystemClock()
        self._location_stale_seconds = location_stale_seconds

    def create_share(
        self,
        user_id: str,
        journey_id: str,
        request: CreateShareRequest,
    ) -> CreateShareResponse:
        journey = self._journeys.get_by_id(journey_id)
        if journey is None or journey.user_id != user_id:
            raise NotFoundError("Journey not found.")

        if is_terminal_state(journey.status):
            raise ConflictError(
                "Cannot create a share link for a completed journey.",
                code="INVALID_STATE_TRANSITION",
            )

        if request.include_location and not journey.location_sharing_enabled:
            raise ConflictError(
                "Enable location sharing consent before sharing live location.",
                code="LOCATION_SHARING_DISABLED",
            )

        now = self._clock.utc_now()
        now_iso = format_utc_iso(now)
        expires_dt = now + timedelta(seconds=request.expires_in_seconds)
        expires_iso = format_utc_iso(expires_dt)
        expires_epoch = int(expires_dt.timestamp())

        raw_token = secrets.token_urlsafe(32)
        token_hash = hash_share_token(raw_token)
        share_id = str(uuid4())
        permissions = SharePermissions(
            include_location=request.include_location,
            include_destination=request.include_destination,
        )

        record = ShareLink(
            token_hash=token_hash,
            share_id=share_id,
            journey_id=journey_id,
            owner_user_id=user_id,
            permissions=permissions,
            expires_at=expires_iso,
            expires_at_epoch=expires_epoch,
            revoked=False,
            created_at=now_iso,
        )
        self._shares.create(record)
        self._journeys.append_event(
            self._build_event(
                journey_id=journey_id,
                event_type="SHARE_CREATED",
                summary="Temporary tracking share link created.",
                metadata={
                    "share_id": share_id,
                    "include_location": permissions.include_location,
                    "expires_at": expires_iso,
                },
                occurred_at=now_iso,
            )
        )
        return CreateShareResponse(
            **ShareSummaryResponse.from_record(record).model_dump(),
            token=raw_token,
            share_path=f"/share/{raw_token}",
        )

    def list_shares(self, user_id: str, journey_id: str) -> list[ShareSummaryResponse]:
        journey = self._journeys.get_by_id(journey_id)
        if journey is None or journey.user_id != user_id:
            raise NotFoundError("Journey not found.")
        records = self._shares.list_by_journey(journey_id)
        return [ShareSummaryResponse.from_record(item) for item in records]

    def revoke_share(
        self,
        user_id: str,
        journey_id: str,
        share_id: str,
    ) -> ShareSummaryResponse:
        journey = self._journeys.get_by_id(journey_id)
        if journey is None or journey.user_id != user_id:
            raise NotFoundError("Journey not found.")

        shares = self._shares.list_by_journey(journey_id)
        target = next((item for item in shares if item.share_id == share_id), None)
        if target is None:
            raise NotFoundError("Share link not found.")

        revoked = self._shares.revoke(target.token_hash, owner_user_id=user_id)
        if not target.revoked:
            self._journeys.append_event(
                self._build_event(
                    journey_id=journey_id,
                    event_type="SHARE_REVOKED",
                    summary="Temporary tracking share link revoked.",
                    metadata={"share_id": share_id},
                    occurred_at=self._clock.utc_now_iso(),
                )
            )
        return ShareSummaryResponse.from_record(revoked)

    def get_public_share(self, raw_token: str) -> PublicShareResponse:
        cleaned = raw_token.strip()
        if not cleaned or len(cleaned) < 16:
            raise NotFoundError("Share link not found or expired.")

        token_hash = hash_share_token(cleaned)
        share = self._shares.get_by_token_hash(token_hash)
        now = self._clock.utc_now()
        if share is None or share.revoked or int(now.timestamp()) >= share.expires_at_epoch:
            raise NotFoundError("Share link not found or expired.")

        journey = self._journeys.get_by_id(share.journey_id)
        if journey is None:
            raise NotFoundError("Share link not found or expired.")

        self._shares.touch_last_accessed(token_hash, accessed_at=format_utc_iso(now))

        public_location: PublicLocationView | None = None
        if (
            share.permissions.include_location
            and journey.location_sharing_enabled
            and not is_terminal_state(journey.status)
        ):
            latest = self._locations.get_latest(journey.journey_id)
            if latest is not None:
                age_seconds = (now - _parse_utc(latest.received_at)).total_seconds()
                public_location = PublicLocationView(
                    latitude=latest.latitude,
                    longitude=latest.longitude,
                    accuracy_meters=latest.accuracy_meters,
                    recorded_at=latest.recorded_at,
                    received_at=latest.received_at,
                    is_stale=age_seconds > self._location_stale_seconds,
                )

        return PublicShareResponse(
            status=journey.status,
            status_message=_PUBLIC_STATUS_MESSAGES[journey.status],
            destination_label=(
                journey.destination_label if share.permissions.include_destination else None
            ),
            started_at=journey.started_at,
            expected_arrival_at=journey.expected_arrival_at,
            next_checkin_due_at=journey.next_checkin_due_at,
            last_updated_at=journey.updated_at,
            location=public_location,
        )

    @staticmethod
    def _build_event(
        *,
        journey_id: str,
        event_type: str,
        summary: str,
        metadata: dict[str, Any],
        occurred_at: str,
    ) -> JourneyEvent:
        event_id = str(uuid4())
        return JourneyEvent(
            journey_id=journey_id,
            occurred_at_event_id=f"{occurred_at}#{event_id}",
            event_id=event_id,
            event_type=event_type,
            actor_type="TRAVELLER",
            summary=summary,
            metadata=metadata,
            occurred_at=occurred_at,
        )
