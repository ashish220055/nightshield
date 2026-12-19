"""Amazon SES v2 email verification and notification adapters."""

from __future__ import annotations

from typing import Any

import boto3
from botocore.exceptions import ClientError

from src.integrations.interfaces import (
    NotificationDispatchRequest,
    NotificationDispatchResult,
    NotificationProvider,
)
from src.models.contact import NotificationChannel
from src.models.health import DependencyCheck
from src.shared.errors import ValidationAppError


class SesContactVerificationAdapter:
    """Deliver 6-digit trusted-contact verification OTP codes via Amazon SES v2."""

    def __init__(
        self,
        *,
        from_address: str,
        client: Any | None = None,
        region: str = "ap-southeast-2",
    ) -> None:
        self._from_address = from_address.strip()
        self._client = client or boto3.client("sesv2", region_name=region)

    def send_challenge(
        self,
        *,
        contact_id: str,
        channel: NotificationChannel,
        destination: str,
        code: str,
    ) -> str:
        if channel == "PUSH":
            return f"in-app-invite:{contact_id}"
        if channel != "EMAIL":
            raise ValidationAppError(
                "SMS verification is not configured; provide an email address for SES verification."
            )
        if not self._from_address:
            raise ValidationAppError("SES sender address is not configured.")

        subject = "NightShield — Trusted Contact Verification Code"
        body_text = (
            "Someone added you as a trusted contact in NightShield.\n\n"
            f"Your verification code is: {code}\n"
            "This code expires in 15 minutes.\n\n"
            "If you also use the NightShield Android or Web app with this email address, "
            "you can sign in and accept the invitation directly from Contacts.\n"
            "If you were not expecting this request, you can ignore or decline it."
        )
        try:
            response = self._client.send_email(
                FromEmailAddress=self._from_address,
                Destination={"ToAddresses": [destination]},
                Content={
                    "Simple": {
                        "Subject": {"Data": subject, "Charset": "UTF-8"},
                        "Body": {"Text": {"Data": body_text, "Charset": "UTF-8"}},
                    }
                },
            )
        except ClientError as exc:
            error_info = exc.response.get("Error", {})
            error_code = str(error_info.get("Code", "SES_ERROR"))
            error_msg = str(error_info.get("Message", "Email delivery rejected by SES."))
            raise ValidationAppError(
                f"Email verification could not be delivered ({error_code}): {error_msg} "
                "You can select App Push instead if your contact uses the NightShield app."
            ) from exc
        return str(response.get("MessageId", ""))

    def health_check(self) -> DependencyCheck:
        if not self._from_address:
            return DependencyCheck(
                name="contact_verification",
                status="degraded",
                detail="SES contact verification missing SES_FROM_ADDRESS.",
            )
        return DependencyCheck(
            name="contact_verification",
            status="ok",
            detail="SES contact verification adapter configured.",
        )


class SesEmailNotificationProvider:
    """Send per-contact alert emails via Amazon SES v2."""

    def __init__(
        self,
        *,
        from_address: str,
        client: Any | None = None,
        region: str = "ap-southeast-2",
    ) -> None:
        self._from_address = from_address.strip()
        self._client = client or boto3.client("sesv2", region_name=region)

    def send(self, request: NotificationDispatchRequest) -> NotificationDispatchResult:
        if request.channel != "EMAIL":
            return NotificationDispatchResult(
                accepted=False,
                provider_name="ses",
                error_code="UNSUPPORTED_CHANNEL",
            )
        if not self._from_address:
            return NotificationDispatchResult(
                accepted=False,
                provider_name="ses",
                error_code="SES_FROM_NOT_CONFIGURED",
            )

        subject = (
            "NightShield Urgent SOS Alert"
            if request.template_key == "SOS_ALERT"
            else "NightShield Safety Notice"
        )
        try:
            response = self._client.send_email(
                FromEmailAddress=self._from_address,
                Destination={"ToAddresses": [request.destination]},
                Content={
                    "Simple": {
                        "Subject": {"Data": subject, "Charset": "UTF-8"},
                        "Body": {"Text": {"Data": request.message_text, "Charset": "UTF-8"}},
                    }
                },
            )
            return NotificationDispatchResult(
                accepted=True,
                provider_name="ses",
                provider_message_id=str(response.get("MessageId", "")),
            )
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", "SES_ERROR"))
            return NotificationDispatchResult(
                accepted=False,
                provider_name="ses",
                error_code=code[:64],
            )

    def health_check(self) -> DependencyCheck:
        if not self._from_address:
            return DependencyCheck(
                name="email_provider",
                status="degraded",
                detail="SES email provider missing SES_FROM_ADDRESS.",
            )
        return DependencyCheck(
            name="email_provider",
            status="ok",
            detail="Amazon SES email provider configured.",
        )


class ChannelRoutingNotificationProvider:
    """Route EMAIL notifications to SES when configured while delegating SMS/fallback."""

    def __init__(
        self,
        *,
        email_provider: NotificationProvider,
        fallback_provider: NotificationProvider,
    ) -> None:
        self._email_provider = email_provider
        self._fallback_provider = fallback_provider

    def send(self, request: NotificationDispatchRequest) -> NotificationDispatchResult:
        if request.channel == "EMAIL":
            return self._email_provider.send(request)
        return self._fallback_provider.send(request)

    def health_check(self) -> DependencyCheck:
        return self._fallback_provider.health_check()
