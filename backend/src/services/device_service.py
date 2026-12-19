"""Multi-device Android FCM push registration, refresh, cleanup, and delivery service."""

from __future__ import annotations

import hashlib
import logging

from src.integrations.interfaces import MobilePushAdapter
from src.models.device import (
    DeleteDeviceResponse,
    DeviceRegistrationResponse,
    DeviceTokenRecord,
    RegisterDeviceRequest,
)
from src.repositories.interfaces import DeviceTokenRepository
from src.shared.clock import Clock, SystemClock
from src.shared.logging import get_logger, log_event


def _token_fingerprint(fcm_token: str) -> str:
    return hashlib.sha256(fcm_token.encode("utf-8")).hexdigest()[:24]


class DeviceService:
    """Manage user Android FCM push registrations and best-effort multi-device delivery."""

    def __init__(
        self,
        *,
        device_repository: DeviceTokenRepository,
        push_adapter: MobilePushAdapter,
        clock: Clock | None = None,
    ) -> None:
        self._devices = device_repository
        self._push = push_adapter
        self._clock = clock or SystemClock()
        self._logger = get_logger(__name__)

    def register_device(
        self,
        user_id: str,
        request: RegisterDeviceRequest,
    ) -> DeviceRegistrationResponse:
        now_iso = self._clock.utc_now_iso()
        existing = self._devices.get_device(user_id, request.device_id)
        endpoint_arn = self._push.register_endpoint(
            fcm_token=request.fcm_token,
            user_id=user_id,
            device_id=request.device_id,
        )
        record = DeviceTokenRecord(
            user_id=user_id,
            device_id=request.device_id,
            platform=request.platform,
            push_provider="FCM",
            endpoint_arn=endpoint_arn,
            token_fingerprint=_token_fingerprint(request.fcm_token),
            enabled=True,
            app_version=request.app_version,
            created_at=existing.created_at if existing is not None else now_iso,
            updated_at=now_iso,
            last_seen_at=now_iso,
        )
        saved = self._devices.upsert_device(record)
        return DeviceRegistrationResponse.from_record(saved)

    def deregister_device(self, user_id: str, device_id: str) -> DeleteDeviceResponse:
        existing = self._devices.get_device(user_id, device_id)
        if existing is not None:
            self._push.delete_endpoint(existing.endpoint_arn)
        deleted = self._devices.delete_device(user_id, device_id)
        return DeleteDeviceResponse(device_id=device_id, deleted=deleted)

    def notify_user_devices(
        self,
        user_id: str,
        *,
        title: str,
        body: str,
        data: dict[str, str],
    ) -> int:
        """Send best-effort push to all enabled devices for user_id; disable stale endpoints."""
        devices = self._devices.list_by_user(user_id)
        log_event(
            self._logger,
            logging.INFO,
            "push.devices_queried",
            device_count=len(devices),
            enabled_count=sum(1 for device in devices if device.enabled),
        )
        delivered_count = 0
        now_iso = self._clock.utc_now_iso()

        for device in devices:
            if not device.enabled:
                continue
            try:
                result = self._push.send_push(
                    endpoint_arn=device.endpoint_arn,
                    title=title,
                    body=body,
                    data=data,
                )
                if result.delivered:
                    delivered_count += 1
                elif result.disable_endpoint:
                    self._devices.disable_device(
                        user_id,
                        device.device_id,
                        updated_at=now_iso,
                    )
                    log_event(
                        self._logger,
                        logging.INFO,
                        "push.device_disabled",
                        device_id=device.device_id,
                        error_code=result.error_code,
                    )
                else:
                    log_event(
                        self._logger,
                        logging.WARNING,
                        "push.delivery_rejected",
                        device_id=device.device_id,
                        error_code=result.error_code,
                    )
            except Exception:
                log_event(
                    self._logger,
                    logging.WARNING,
                    "push.delivery_error",
                    device_id=device.device_id,
                )
        return delivered_count
