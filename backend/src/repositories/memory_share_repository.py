"""In-memory ShareRepository for unit tests and local development."""

from __future__ import annotations

from src.models.share import ShareLink
from src.shared.errors import ConflictError, NotFoundError


class InMemoryShareRepository:
    """In-memory ShareLinks store keyed by SHA-256 token_hash."""

    def __init__(self) -> None:
        self._shares: dict[str, ShareLink] = {}

    def create(self, share: ShareLink) -> ShareLink:
        if share.token_hash in self._shares:
            raise ConflictError("Share token collision detected.")
        stored = share.model_copy(deep=True)
        self._shares[share.token_hash] = stored
        return stored.model_copy(deep=True)

    def get_by_token_hash(self, token_hash: str) -> ShareLink | None:
        stored = self._shares.get(token_hash)
        return stored.model_copy(deep=True) if stored is not None else None

    def list_by_journey(self, journey_id: str) -> list[ShareLink]:
        items = [
            item.model_copy(deep=True)
            for item in self._shares.values()
            if item.journey_id == journey_id
        ]
        items.sort(key=lambda item: (item.created_at, item.share_id), reverse=True)
        return items

    def revoke(self, token_hash: str, *, owner_user_id: str) -> ShareLink:
        existing = self._shares.get(token_hash)
        if existing is None or existing.owner_user_id != owner_user_id:
            raise NotFoundError("Share link not found.")
        updated = existing.model_copy(update={"revoked": True})
        self._shares[token_hash] = updated
        return updated.model_copy(deep=True)

    def touch_last_accessed(self, token_hash: str, *, accessed_at: str) -> None:
        existing = self._shares.get(token_hash)
        if existing is not None:
            self._shares[token_hash] = existing.model_copy(update={"last_accessed_at": accessed_at})
