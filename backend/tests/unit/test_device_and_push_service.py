"""Unit tests for DeviceService, SnsMobilePushAdapter, and scheduler push delivery."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from botocore.exceptions import ClientError
from src.domain.escalation_policy import EscalationPolicy
from src.integrations.interfaces import PushSendResult
from src.integrations.mocks import (
    MockContactVerificationAdapter,
    MockMobilePushAdapter,
    MockNotificationProvider,
    MockOutboxQueueAdapter,
    MockSchedulerAdapter,
)
from src.integrations.sns_push_adapter import SnsMobilePushAdapter
from src.models.checkin import ScheduledEventPayload
from src.models.contact import CreateContactRequest, VerifyContactRequest
from src.models.device import RegisterDeviceRequest
from src.models.journey import CreateJourneyRequest
from src.repositories.memory_checkin_repository import InMemoryCheckInRepository
from src.repositories.memory_contact_repository import InMemoryContactRepository
from src.repositories.memory_device_repository import InMemoryDeviceTokenRepository
from src.repositories.memory_journey_repository import InMemoryJourneyRepository
from src.repositories.memory_outbox_repository import InMemoryNotificationOutboxRepository
from src.repositories.memory_user_repository import InMemoryUserRepository
from src.services.checkin_service import CheckInService
from src.services.contact_service import ContactService
from src.services.device_service import DeviceService
from src.services.escalation_service import EscalationService
from src.services.journey_service import JourneyService
from src.services.notification_service import NotificationService
from src.shared.auth import AuthenticatedUser
from src.shared.clock import FrozenClock


class _StubSnsClient:
    def __init__(self) -> None:
        self.created = 0
        self.updated_attrs: list[dict[str, Any]] = []
        self.published: list[dict[str, Any]] = []
        self.deleted: list[str] = []
        self.duplicate_arn: str | None = None
        self.publish_error_code: str | None = None

    def create_platform_endpoint(self, **kwargs: Any) -> dict[str, str]:
        self.created += 1
        if self.duplicate_arn:
            raise ClientError(
                {
                    "Error": {
                        "Code": "InvalidParameter",
                        "Message": (
                            f"Invalid parameter: Token Reason: Endpoint {self.duplicate_arn} "
                            "already exists"
                        ),
                    }
                },
                "CreatePlatformEndpoint",
            )
        return {
            "EndpointArn": (
                f"arn:aws:sns:ap-south-1:123456789012:endpoint/GCM/app/{kwargs['CustomUserData']}"
            )
        }

    def set_endpoint_attributes(self, **kwargs: Any) -> dict[str, Any]:
        self.updated_attrs.append(kwargs)
        return {}

    def publish(self, **kwargs: Any) -> dict[str, str]:
        if self.publish_error_code:
            raise ClientError(
                {"Error": {"Code": self.publish_error_code, "Message": "disabled"}},
                "Publish",
            )
        self.published.append(kwargs)
        return {"MessageId": "sns-fcm-msg-1"}

    def delete_endpoint(self, **kwargs: Any) -> dict[str, Any]:
        self.deleted.append(str(kwargs["EndpointArn"]))
        return {}


def test_multi_device_registration_refresh_disable_and_deregister() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 23, 0, 0, tzinfo=UTC))
    repo = InMemoryDeviceTokenRepository()
    push = MockMobilePushAdapter()
    svc = DeviceService(device_repository=repo, push_adapter=push, clock=clock)

    d1 = svc.register_device(
        "user-1",
        RegisterDeviceRequest(
            device_id="device-android-1",
            fcm_token="fcm-token-primary-device-123456",
            app_version="0.1.0",
        ),
    )
    d2 = svc.register_device(
        "user-1",
        RegisterDeviceRequest(
            device_id="device-android-2",
            fcm_token="fcm-token-tablet-device-654321",
            app_version="0.1.0",
        ),
    )
    assert d1.enabled is True
    assert d2.enabled is True
    assert len(repo.list_by_user("user-1")) == 2

    # Refresh token on device 1 updates existing row cleanly.
    clock.advance(60)
    svc.register_device(
        "user-1",
        RegisterDeviceRequest(
            device_id="device-android-1",
            fcm_token="fcm-token-refreshed-device-999999",
        ),
    )
    assert len(repo.list_by_user("user-1")) == 2

    sent = svc.notify_user_devices(
        "user-1",
        title="Check-In Reminder",
        body="Please confirm.",
        data={"type": "CHECKIN_REMINDER"},
    )
    assert sent == 2
    assert len(push.sent_pushes) == 2

    # Expired/disabled endpoint gets marked enabled=False automatically.
    push.fail_disabled = True
    failed_count = svc.notify_user_devices(
        "user-1",
        title="Test",
        body="Test",
        data={},
    )
    assert failed_count == 0
    assert all(not item.enabled for item in repo.list_by_user("user-1"))

    deleted = svc.deregister_device("user-1", "device-android-1")
    assert deleted.deleted is True
    assert len(repo.list_by_user("user-1")) == 1


def test_sns_mobile_push_adapter_handles_duplicate_endpoint_and_disabled() -> None:
    sns_client = _StubSnsClient()
    adapter = SnsMobilePushAdapter(
        platform_application_arn="arn:aws:sns:ap-south-1:123456789012:app/GCM/nightshield",
        sns_client=sns_client,
    )

    arn = adapter.register_endpoint(
        fcm_token="token-abc-1234567890",
        user_id="user-1",
        device_id="dev-1",
    )
    assert "user-1:dev-1" in arn

    sns_client.duplicate_arn = arn
    reused = adapter.register_endpoint(
        fcm_token="token-new-1234567890",
        user_id="user-1",
        device_id="dev-1",
    )
    assert reused == arn
    assert len(sns_client.updated_attrs) == 1
    assert sns_client.updated_attrs[0]["Attributes"]["Enabled"] == "true"

    ok = adapter.send_push(
        endpoint_arn=arn,
        title="Reminder",
        body="Due soon",
        data={"type": "CHECKIN_REMINDER"},
    )
    assert ok == PushSendResult(delivered=True, message_id="sns-fcm-msg-1")

    sns_client.publish_error_code = "EndpointDisabled"
    disabled = adapter.send_push(
        endpoint_arn=arn,
        title="Reminder",
        body="Due soon",
        data={},
    )
    assert disabled.delivered is False
    assert disabled.disable_endpoint is True

    adapter.delete_endpoint(arn)
    assert sns_client.deleted == [arn]


def test_scheduler_events_deliver_push_for_reminder_overdue_and_escalation() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 23, 0, 0, tzinfo=UTC))
    user_repo = InMemoryUserRepository()
    contact_repo = InMemoryContactRepository()
    journey_repo = InMemoryJourneyRepository(user_repository=user_repo)
    checkin_repo = InMemoryCheckInRepository(journey_repository=journey_repo)
    outbox_repo = InMemoryNotificationOutboxRepository()
    device_repo = InMemoryDeviceTokenRepository()
    push_adapter = MockMobilePushAdapter()

    device_svc = DeviceService(
        device_repository=device_repo, push_adapter=push_adapter, clock=clock
    )
    user = AuthenticatedUser(user_id="u-push-1", email="asha@example.com")
    device_svc.register_device(
        user.user_id,
        RegisterDeviceRequest(device_id="android-phone-1", fcm_token="fcm-phone-1234567890"),
    )

    contact_svc = ContactService(
        contact_repository=contact_repo,
        user_repository=user_repo,
        verification_adapter=MockContactVerificationAdapter(),
        clock=clock,
        otp_generator=lambda: "123456",
    )
    contact = contact_svc.create_contact(
        user.user_id,
        CreateContactRequest(name="Priya", email="p@example.com", notification_channels=["EMAIL"]),
    )
    contact_svc.verify_contact(
        user.user_id, contact.contact_id, VerifyContactRequest(code="123456")
    )

    notif_svc = NotificationService(
        outbox_repository=outbox_repo,
        contact_repository=contact_repo,
        journey_repository=journey_repo,
        user_repository=user_repo,
        queue=MockOutboxQueueAdapter(),
        provider=MockNotificationProvider(),
        clock=clock,
    )
    esc_svc = EscalationService(
        journey_repository=journey_repo,
        notification_service=notif_svc,
        device_service=device_svc,
        scheduler=MockSchedulerAdapter(),
        clock=clock,
        policy=EscalationPolicy(),
    )
    checkin_svc = CheckInService(
        journey_repository=journey_repo,
        checkin_repository=checkin_repo,
        user_repository=user_repo,
        scheduler=MockSchedulerAdapter(),
        notification_service=notif_svc,
        device_service=device_svc,
        clock=clock,
    )
    journey_svc = JourneyService(
        journey_repository=journey_repo,
        user_repository=user_repo,
        contact_repository=contact_repo,
        checkin_repository=checkin_repo,
        checkin_service=checkin_svc,
        notification_service=notif_svc,
        clock=clock,
    )
    created = journey_svc.create_journey(
        user,
        CreateJourneyRequest(
            destination_label="Hostel",
            expected_arrival_at=clock.utc_now() + timedelta(hours=1),
            checkin_interval_seconds=900,
            grace_period_seconds=180,
            contact_ids=[contact.contact_id],
            location_sharing_enabled=False,
            start_immediately=True,
        ),
    )
    assert created.current_checkin is not None

    clock.advance(785)
    checkin_svc.process_reminder_event(
        ScheduledEventPayload(
            event_id="evt-rem-1",
            journey_id=created.journey_id,
            checkin_id=created.current_checkin.checkin_id,
            expected_journey_version=1,
            event_type="CHECKIN_REMINDER",
            scheduled_for=created.current_checkin.reminder_at,
        )
    )
    clock.advance(120)
    checkin_svc.process_deadline_event(
        ScheduledEventPayload(
            event_id="evt-dl-1",
            journey_id=created.journey_id,
            checkin_id=created.current_checkin.checkin_id,
            expected_journey_version=1,
            event_type="CHECKIN_DEADLINE",
            scheduled_for=created.current_checkin.due_at,
        )
    )
    clock.advance(185)
    esc_svc.process_escalation_event(
        ScheduledEventPayload(
            event_id="evt-esc-1",
            journey_id=created.journey_id,
            checkin_id=created.current_checkin.checkin_id,
            expected_journey_version=2,
            event_type="ESCALATION_STEP",
            scheduled_for=clock.utc_now_iso(),
        )
    )

    types = [item.data["type"] for item in push_adapter.sent_pushes]
    assert types == ["CHECKIN_REMINDER", "JOURNEY_OVERDUE", "ESCALATION_STARTED"]
