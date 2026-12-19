"""Unit and security tests for M11 Contact App Push (FCM) and Amazon SES email."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from botocore.exceptions import ClientError
from src.integrations.interfaces import NotificationDispatchRequest
from src.integrations.mocks import (
    MockContactVerificationAdapter,
    MockMobilePushAdapter,
    MockNotificationProvider,
    MockOutboxQueueAdapter,
)
from src.integrations.ses_provider import (
    ChannelRoutingNotificationProvider,
    SesContactVerificationAdapter,
    SesEmailNotificationProvider,
)
from src.models.contact import CreateContactRequest, VerifyContactRequest
from src.models.device import RegisterDeviceRequest
from src.models.journey import Journey, JourneyEvent
from src.models.user import UserProfile
from src.repositories.memory_contact_repository import InMemoryContactRepository
from src.repositories.memory_device_repository import InMemoryDeviceTokenRepository
from src.repositories.memory_journey_repository import InMemoryJourneyRepository
from src.repositories.memory_outbox_repository import InMemoryNotificationOutboxRepository
from src.repositories.memory_user_repository import InMemoryUserRepository
from src.services.contact_service import ContactService
from src.services.device_service import DeviceService
from src.services.notification_service import NotificationService
from src.shared.clock import FrozenClock
from src.shared.config import Settings
from src.shared.errors import ForbiddenError, ValidationAppError


class _FakeSesClient:
    def __init__(self, *, fail_error_code: str | None = None) -> None:
        self.sent_calls: list[dict[str, Any]] = []
        self._fail_error_code = fail_error_code

    def send_email(self, **kwargs: Any) -> dict[str, str]:
        if self._fail_error_code:
            raise ClientError(
                error_response={
                    "Error": {"Code": self._fail_error_code, "Message": "SES rejected"}
                },
                operation_name="SendEmail",
            )
        self.sent_calls.append(kwargs)
        return {"MessageId": f"ses-msg-{len(self.sent_calls)}"}


def test_ses_config_guardrails() -> None:
    with pytest.raises(ValueError, match="SES_FROM_ADDRESS"):
        Settings.model_validate(
            {"app_env": "prod", "email_provider": "ses", "ses_from_address": ""}
        )

    with pytest.raises(ValueError, match="EMAIL_PROVIDER=mock"):
        Settings.model_validate(
            {
                "app_env": "dev",
                "email_provider": "ses",
                "ses_from_address": "alerts@example.com",
                "dev_mock_contact_otp": "123456",
            }
        )

    valid = Settings.model_validate(
        {
            "app_env": "prod",
            "notification_provider": "mock",
            "enable_real_sms": False,
            "email_provider": "ses",
            "ses_from_address": "alerts@example.com",
        }
    )
    assert valid.email_provider == "ses"


def test_ses_adapters_and_channel_router() -> None:
    fake_client = _FakeSesClient()
    verifier = SesContactVerificationAdapter(
        from_address="sender@example.com",
        client=fake_client,
    )
    msg_id = verifier.send_challenge(
        contact_id="c-1",
        channel="EMAIL",
        destination="friend@example.com",
        code="654321",
    )
    assert msg_id == "ses-msg-1"
    assert "654321" in fake_client.sent_calls[0]["Content"]["Simple"]["Body"]["Text"]["Data"]
    assert verifier.health_check().status == "ok"

    push_invite_id = verifier.send_challenge(
        contact_id="c-push",
        channel="PUSH",
        destination="friend@example.com",
        code="654321",
    )
    assert push_invite_id == "in-app-invite:c-push"
    assert len(fake_client.sent_calls) == 1

    failing_verifier = SesContactVerificationAdapter(
        from_address="sender@example.com",
        client=_FakeSesClient(fail_error_code="MessageRejected"),
    )
    with pytest.raises(ValidationAppError, match="MessageRejected"):
        failing_verifier.send_challenge(
            contact_id="c-fail",
            channel="EMAIL",
            destination="unverified@example.com",
            code="654321",
        )

    ses_provider = SesEmailNotificationProvider(
        from_address="sender@example.com",
        client=fake_client,
    )
    mock_fallback = MockNotificationProvider()
    router = ChannelRoutingNotificationProvider(
        email_provider=ses_provider,
        fallback_provider=mock_fallback,
    )

    email_result = router.send(
        NotificationDispatchRequest(
            notification_id="n-1",
            journey_id="j-1",
            recipient_contact_id="c-1",
            channel="EMAIL",
            destination="friend@example.com",
            template_key="SOS_ALERT",
            message_text="Urgent SOS alert",
        )
    )
    assert email_result.accepted is True
    assert email_result.provider_name == "ses"
    assert email_result.provider_message_id == "ses-msg-2"

    sms_result = router.send(
        NotificationDispatchRequest(
            notification_id="n-2",
            journey_id="j-1",
            recipient_contact_id="c-1",
            channel="SMS",
            destination="+919999999999",
            template_key="SOS_ALERT",
            message_text="Urgent SOS alert",
        )
    )
    assert sms_result.provider_name == "mock"

    failing_ses = SesEmailNotificationProvider(
        from_address="sender@example.com",
        client=_FakeSesClient(fail_error_code="MessageRejected"),
    )
    failed = failing_ses.send(
        NotificationDispatchRequest(
            notification_id="n-3",
            journey_id="j-1",
            recipient_contact_id="c-1",
            channel="EMAIL",
            destination="unverified@example.com",
            template_key="SOS_ALERT",
            message_text="Test",
        )
    )
    assert failed.accepted is False
    assert failed.error_code == "MessageRejected"


def test_contact_invite_anti_enumeration_accept_decline_and_push_linking() -> None:
    clock = FrozenClock(datetime(2026, 12, 20, 2, 0, 0, tzinfo=UTC))
    now_iso = clock.utc_now_iso()
    users = InMemoryUserRepository()
    contacts = InMemoryContactRepository()
    users.create_if_absent(
        UserProfile(
            user_id="traveller-1",
            display_name="Asha",
            email="asha@example.com",
            created_at=now_iso,
            updated_at=now_iso,
        )
    )
    users.create_if_absent(
        UserProfile(
            user_id="contact-user-2",
            display_name="Riya",
            email="riya@example.com",
            created_at=now_iso,
            updated_at=now_iso,
        )
    )
    users.create_if_absent(
        UserProfile(
            user_id="stranger-3",
            display_name="Stranger",
            email="stranger@example.com",
            created_at=now_iso,
            updated_at=now_iso,
        )
    )

    service = ContactService(
        contact_repository=contacts,
        user_repository=users,
        verification_adapter=MockContactVerificationAdapter(),
        clock=clock,
        otp_generator=lambda: "112233",
    )

    # Creating a contact never leaks whether the email has an app account.
    created = service.create_contact(
        "traveller-1",
        CreateContactRequest(
            name="Riya",
            email="Riya@Example.com",
            relationship="Sister",
            notification_channels=["EMAIL"],
        ),
    )
    assert created.verification_status == "PENDING"
    assert created.app_push_linked is False

    # Unrelated user cannot view or accept Riya's invite.
    assert service.list_incoming_invites("stranger-3", "stranger@example.com") == []
    with pytest.raises(ForbiddenError):
        service.accept_invite(
            "stranger-3",
            "stranger@example.com",
            owner_user_id="traveller-1",
            contact_id=created.contact_id,
        )

    # Riya sees the pending invite and accepts it inside the app.
    invites = service.list_incoming_invites("contact-user-2", "riya@example.com")
    assert len(invites) == 1
    assert invites[0].traveller_display_name == "Asha"

    accepted = service.accept_invite(
        "contact-user-2",
        "riya@example.com",
        owner_user_id="traveller-1",
        contact_id=created.contact_id,
    )
    assert accepted.verification_status == "VERIFIED"
    assert accepted.app_push_linked is True
    assert "PUSH" in accepted.notification_channels

    # OTP path also links matching app user automatically.
    second = service.create_contact(
        "traveller-1",
        CreateContactRequest(
            name="Stranger Verified",
            email="stranger@example.com",
            notification_channels=["EMAIL"],
        ),
    )
    verified = service.verify_contact(
        "traveller-1",
        second.contact_id,
        VerifyContactRequest(code="112233"),
    )
    assert verified.app_push_linked is True
    assert "PUSH" in verified.notification_channels

    # Declining revokes and clears linked user.
    declined = service.decline_invite(
        "stranger-3",
        "stranger@example.com",
        owner_user_id="traveller-1",
        contact_id=second.contact_id,
    )
    assert declined.verification_status == "REVOKED"
    assert declined.app_push_linked is False


def test_notification_service_dispatches_contact_app_push_and_email() -> None:
    clock = FrozenClock(datetime(2026, 12, 20, 2, 0, 0, tzinfo=UTC))
    now_iso = clock.utc_now_iso()
    users = InMemoryUserRepository()
    contacts = InMemoryContactRepository()
    journeys = InMemoryJourneyRepository(user_repository=users)
    outbox = InMemoryNotificationOutboxRepository()
    queue = MockOutboxQueueAdapter()
    devices_repo = InMemoryDeviceTokenRepository()
    push_adapter = MockMobilePushAdapter()
    device_service = DeviceService(
        device_repository=devices_repo,
        push_adapter=push_adapter,
        clock=clock,
    )
    ses_client = _FakeSesClient()
    email_provider = ChannelRoutingNotificationProvider(
        email_provider=SesEmailNotificationProvider(
            from_address="sender@example.com",
            client=ses_client,
        ),
        fallback_provider=MockNotificationProvider(),
    )

    users.create_if_absent(
        UserProfile(
            user_id="traveller-1",
            display_name="Asha",
            email="asha@example.com",
            created_at=now_iso,
            updated_at=now_iso,
        )
    )
    users.create_if_absent(
        UserProfile(
            user_id="contact-user-2",
            display_name="Riya",
            email="riya@example.com",
            created_at=now_iso,
            updated_at=now_iso,
        )
    )
    device_service.register_device(
        "contact-user-2",
        RegisterDeviceRequest(
            device_id="riya-android-1",
            platform="ANDROID",
            fcm_token="fcm-token-riya-1234567890",
        ),
    )

    contact_service = ContactService(
        contact_repository=contacts,
        user_repository=users,
        verification_adapter=MockContactVerificationAdapter(),
        clock=clock,
    )
    created = contact_service.create_contact(
        "traveller-1",
        CreateContactRequest(
            name="Riya",
            email="riya@example.com",
            notification_channels=["EMAIL", "PUSH"],
        ),
    )
    contact_service.accept_invite(
        "contact-user-2",
        "riya@example.com",
        owner_user_id="traveller-1",
        contact_id=created.contact_id,
    )

    arrival_iso = (clock.utc_now() + timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%SZ")
    journey = Journey(
        journey_id="j-push-1",
        user_id="traveller-1",
        status="ESCALATING",
        destination_label="Indiranagar",
        started_at=now_iso,
        expected_arrival_at=arrival_iso,
        checkin_interval_seconds=600,
        grace_period_seconds=180,
        escalation_level=1,
        contact_ids=[created.contact_id],
        version=2,
        created_at=now_iso,
        updated_at=now_iso,
    )
    journeys.create_journey(
        journey,
        event=JourneyEvent(
            journey_id=journey.journey_id,
            occurred_at_event_id=f"{now_iso}#evt-1",
            event_id="evt-1",
            event_type="SOS_TRIGGERED",
            actor_type="TRAVELLER",
            summary="SOS",
            occurred_at=now_iso,
        ),
        acquire_active_guard=False,
    )

    notif_service = NotificationService(
        outbox_repository=outbox,
        contact_repository=contacts,
        journey_repository=journeys,
        user_repository=users,
        queue=queue,
        provider=email_provider,
        device_service=device_service,
        clock=clock,
    )
    queued_ids = notif_service.queue_for_verified_contacts(
        journey,
        event_id="evt-sos-1",
        template_key="SOS_ALERT",
    )
    assert len(queued_ids) == 2

    for nid in queued_ids:
        assert notif_service.dispatch_notification(nid) is True

    assert len(ses_client.sent_calls) == 1
    assert ses_client.sent_calls[0]["Destination"]["ToAddresses"] == ["riya@example.com"]
    assert len(push_adapter.sent_pushes) == 1
    assert push_adapter.sent_pushes[0].title == "NightShield Urgent SOS Alert"
    assert push_adapter.sent_pushes[0].data["recipient_role"] == "TRUSTED_CONTACT"


def test_dynamo_contact_mark_verified_has_no_unused_expression_values() -> None:
    from src.repositories.dynamo_contact_repository import DynamoContactRepository

    captured_calls: list[dict[str, Any]] = []

    class _FakeTable:
        def update_item(self, **kwargs: Any) -> dict[str, Any]:
            captured_calls.append(kwargs)
            return {
                "Attributes": {
                    "user_id": kwargs["Key"]["user_id"],
                    "contact_id": kwargs["Key"]["contact_id"],
                    "name": "Friend",
                    "email": "friend@example.com",
                    "verification_status": "VERIFIED",
                    "verified_at": "2026-12-19T12:00:00Z",
                    "notification_channels": ["PUSH"],
                    "linked_user_id": "user-contact-1",
                    "created_at": "2026-12-19T11:00:00Z",
                    "updated_at": "2026-12-19T12:00:00Z",
                }
            }

    class _FakeDynamo:
        def Table(self, name: str) -> _FakeTable:
            del name
            return _FakeTable()

    repo = DynamoContactRepository("contacts-table", client=_FakeDynamo())
    repo.mark_verified(
        "user-1",
        "contact-1",
        verified_at="2026-12-19T12:00:00Z",
        linked_user_id="user-contact-1",
        notification_channels=["PUSH"],
    )
    call = captured_calls[0]
    combined_expr = f"{call['UpdateExpression']} {call['ConditionExpression']}"
    for placeholder in call["ExpressionAttributeValues"]:
        assert placeholder in combined_expr, f"Unused placeholder {placeholder}"
