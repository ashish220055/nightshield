"""AWS SNS Platform Application adapter for Android FCM remote push delivery."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import boto3
from botocore.exceptions import ClientError

from src.integrations.interfaces import PushSendResult
from src.models.health import DependencyCheck
from src.shared.logging import get_logger, log_event

_EXISTING_ENDPOINT_RE = re.compile(r"Endpoint (arn:aws:sns:[^ ]+) already exists")


class SnsMobilePushAdapter:
    """Manage SNS FCM Platform Endpoints and deliver Android push notifications."""

    def __init__(
        self,
        *,
        platform_application_arn: str,
        sns_client: Any | None = None,
        region: str = "ap-south-1",
    ) -> None:
        self._platform_application_arn = platform_application_arn.strip()
        self._sns = sns_client or boto3.client("sns", region_name=region)
        self._logger = get_logger(__name__)

    def register_endpoint(
        self,
        *,
        fcm_token: str,
        user_id: str,
        device_id: str,
    ) -> str:
        if not self._platform_application_arn:
            raise ValueError("SNS_FCM_PLATFORM_APP_ARN is not configured.")

        custom_data = f"{user_id}:{device_id}"
        try:
            response = self._sns.create_platform_endpoint(
                PlatformApplicationArn=self._platform_application_arn,
                Token=fcm_token,
                CustomUserData=custom_data,
            )
            return str(response["EndpointArn"])
        except ClientError as exc:
            message = str(exc.response.get("Error", {}).get("Message", ""))
            match = _EXISTING_ENDPOINT_RE.search(message)
            if match:
                existing_arn = match.group(1)
                self._sns.set_endpoint_attributes(
                    EndpointArn=existing_arn,
                    Attributes={
                        "Token": fcm_token,
                        "Enabled": "true",
                        "CustomUserData": custom_data,
                    },
                )
                return existing_arn
            raise

    def delete_endpoint(self, endpoint_arn: str) -> None:
        if not endpoint_arn.startswith("arn:aws:sns:") or ":000000000000:" in endpoint_arn:
            return
        try:
            self._sns.delete_endpoint(EndpointArn=endpoint_arn)
        except ClientError:
            return

    def send_push(
        self,
        *,
        endpoint_arn: str,
        title: str,
        body: str,
        data: dict[str, str],
    ) -> PushSendResult:
        if not self._platform_application_arn:
            return PushSendResult(delivered=False, error_code="PUSH_NOT_CONFIGURED")

        gcm_payload = {
            "notification": {"title": title, "body": body},
            "data": data,
        }
        message = json.dumps({"default": body, "GCM": json.dumps(gcm_payload)})
        try:
            resp = self._sns.publish(
                TargetArn=endpoint_arn,
                Message=message,
                MessageStructure="json",
            )
            return PushSendResult(
                delivered=True,
                message_id=str(resp.get("MessageId", "")) or None,
            )
        except ClientError as exc:
            error_info = exc.response.get("Error", {})
            code = str(error_info.get("Code", "SNS_ERROR"))
            detail = str(error_info.get("Message", ""))[:200]
            log_event(
                self._logger,
                logging.WARNING,
                "sns.publish_client_error",
                error_code=code,
                detail=detail,
            )
            if code in ("EndpointDisabled", "InvalidParameter", "NotFound"):
                return PushSendResult(
                    delivered=False,
                    disable_endpoint=True,
                    error_code=code,
                )
            return PushSendResult(delivered=False, error_code=code)

    def health_check(self) -> DependencyCheck:
        if not self._platform_application_arn:
            return DependencyCheck(
                name="mobile_push",
                status="ok",
                detail="SNS FCM push disabled (SNS_FCM_PLATFORM_APP_ARN unset).",
            )
        return DependencyCheck(
            name="mobile_push",
            status="ok",
            detail="SNS FCM Platform Application configured.",
        )
