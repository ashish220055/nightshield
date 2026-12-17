"""Application service for authenticated traveller profile operations."""

from __future__ import annotations

from src.models.user import MeResponse, UpdateMeRequest, UserProfile
from src.repositories.interfaces import UserRepository
from src.shared.auth import AuthenticatedUser
from src.shared.clock import Clock, SystemClock


def _default_display_name(auth_user: AuthenticatedUser) -> str:
    if auth_user.display_name:
        return auth_user.display_name[:100]
    if auth_user.email:
        local_part = auth_user.email.partition("@")[0].strip()
        if local_part:
            return local_part[:100]
    return "Traveller"


class UserService:
    """Read, initialize, and update the caller's profile using authenticated identity claims."""

    def __init__(self, *, repository: UserRepository, clock: Clock | None = None) -> None:
        self._repository = repository
        self._clock = clock or SystemClock()

    def get_or_create_me(self, auth_user: AuthenticatedUser) -> MeResponse:
        existing = self._repository.get_by_id(auth_user.user_id)
        if existing is not None:
            return MeResponse.from_profile(existing)

        now_iso = self._clock.utc_now_iso()
        profile = UserProfile(
            user_id=auth_user.user_id,
            display_name=_default_display_name(auth_user),
            email=auth_user.email,
            created_at=now_iso,
            updated_at=now_iso,
        )
        created = self._repository.create_if_absent(profile)
        return MeResponse.from_profile(created)

    def update_me(self, auth_user: AuthenticatedUser, request: UpdateMeRequest) -> MeResponse:
        # Ensure profile exists before applying partial updates.
        self.get_or_create_me(auth_user)
        clear_phone = "phone_e164" in request.model_fields_set and request.phone_e164 is None
        updated = self._repository.update_profile(
            auth_user.user_id,
            display_name=request.display_name,
            phone_e164=request.phone_e164,
            clear_phone=clear_phone,
            timezone=request.timezone,
            preferences=request.preferences,
            updated_at=self._clock.utc_now_iso(),
        )
        return MeResponse.from_profile(updated)
