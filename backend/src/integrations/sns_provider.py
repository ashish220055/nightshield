"""Amazon SNS notification provider with explicit real-SMS safety guardrails."""

from __future__ import annotations

from typing import Any

import boto3
from botocore.exceptions import ClientError

from src.integrations.interfaces import NotificationDispatchRequest, NotificationDispatchResult
from src.models.health import DependencyCheck


class SnsNotificationProvider:
    """Publish approved notifications via Amazon SNS when explicitly enabled."""

    def __init__(
        self,
        *,
        enable_real_sms: bool = False,
        topic_arn: str = "",
        client: Any | None = None,
        region: str = "ap-south-1",
    ) -> None:
        self._enable_real_sms = enable_real_sms
        self._topic_arn = topic_arn
        self._client = client or boto3.client("sns", region_name=region)

    def send(self, request: NotificationDispatchRequest) -> NotificationDispatchResult:
        if request.channel == "SMS":
            if not self._enable_real_sms:
                return NotificationDispatchResult(
                    accepted=False,
                    provider_name="sns",
                    error_code="REAL_SMS_DISABLED",
                )
            try:
                response = self._client.publish(
                    PhoneNumber=request.destination,
                    Message=request.message_text,
                    MessageAttributes={
                        "AWS.SNS.SMS.SMSType": {
                            "DataType": "String",
                            "StringValue": "Transactional",
                        }
                    },
                )
                return NotificationDispatchResult(
                    accepted=True,
                    provider_name="sns",
                    provider_message_id=str(response.get("MessageId", "")),
                )
            except ClientError as exc:
                code = str(exc.response.get("Error", {}).get("Code", "SNS_ERROR"))
                return NotificationDispatchResult(
                    accepted=False,
                    provider_name="sns",
                    error_code=code[:64],
                )

        if not self._topic_arn:
            return NotificationDispatchResult(
                accepted=False,
                provider_name="sns",
                error_code="SNS_TOPIC_NOT_CONFIGURED",
            )

        try:
            response = self._client.publish(
                TopicArn=self._topic_arn,
                Subject="NightShield Safety Notice",
                Message=request.message_text,
            )
            return NotificationDispatchResult(
                accepted=True,
                provider_name="sns",
                provider_message_id=str(response.get("MessageId", "")),
            )
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", "SNS_ERROR"))
            return NotificationDispatchResult(
                accepted=False,
                provider_name="sns",
                error_code=code[:64],
            )

    def health_check(self) -> DependencyCheck:
        if not self._topic_arn and not self._enable_real_sms:
            return DependencyCheck(
                name="notification_provider",
                status="ok",
                detail="SNS provider initialized with real SMS disabled.",
            )
        try:
            if self._topic_arn:
                self._client.get_topic_attributes(TopicArn=self._topic_arn)
            return DependencyCheck(
                name="notification_provider",
                status="ok",
                detail="SNS notification provider ready.",
            )
        except ClientError:
            return DependencyCheck(
                name="notification_provider",
                status="degraded",
                detail="Unable to verify SNS topic attributes.",
            )
