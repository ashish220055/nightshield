"""Contract tests validating infra/template.yaml security and cost guardrails."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

TEMPLATE_PATH = Path(__file__).resolve().parents[3] / "infra" / "template.yaml"


def _find_cfn_lint() -> str:
    sibling = Path(sys.executable).with_name(
        "cfn-lint.exe" if sys.platform.startswith("win") else "cfn-lint"
    )
    if sibling.exists():
        return str(sibling)
    found = shutil.which("cfn-lint")
    if found:
        return found
    raise AssertionError("cfn-lint executable not found in current environment")


def test_sam_template_passes_cfn_lint() -> None:
    result = subprocess.run(
        [_find_cfn_lint(), str(TEMPLATE_PATH)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"cfn-lint failed:\n{result.stdout}\n{result.stderr}"


def test_sam_template_has_no_hardcoded_account_ids_or_wildcard_iam() -> None:
    content = TEMPLATE_PATH.read_text(encoding="utf-8")

    # Ensure no 12-digit AWS account IDs appear in the template.
    assert not re.search(r":\d{12}:", content)

    # Ensure no wildcard IAM Resource: "*" or Action: "*" exists.
    assert not re.search(r"Resource:\s*['\"]?\*['\"]?", content)
    assert not re.search(r"Action:\s*\n\s*-\s*['\"]?\*['\"]?", content)


def test_sam_template_enforces_core_security_and_cost_settings() -> None:
    content = TEMPLATE_PATH.read_text(encoding="utf-8")

    assert "BillingMode: PAY_PER_REQUEST" in content
    assert "SSEEnabled: true" in content
    assert "RetentionInDays: !Ref LogRetentionDays" in content
    assert "Authorizer: CognitoJwtAuthorizer" in content
    assert "ENABLE_REAL_SMS: !Ref EnableRealSms" in content
    assert 'ALLOW_LOCAL_AUTH_BYPASS: "false"' in content
    assert "TrustedContactsTable:" in content
    assert "ContactsFunction:" in content
    assert "JourneysTable:" in content
    assert "JourneyEventsTable:" in content
    assert "IdempotencyRecordsTable:" in content
    assert "JourneysFunction:" in content
    assert "CheckInsTable:" in content
    assert "NightShieldScheduleGroup:" in content
    assert "ReminderProcessorFunction:" in content
    assert "DeadlineProcessorFunction:" in content
    assert "NotificationOutboxTable:" in content
    assert "NotificationDispatchQueue:" in content
    assert "NotificationDispatchDLQ:" in content
    assert "EscalationProcessorFunction:" in content
    assert "OutboxDispatcherFunction:" in content
    assert "ShareLinksTable:" in content
    assert "JourneyLocationsTable:" in content
    assert "PublicSharesFunction:" in content
    assert "TriggerSos:" in content
    assert "OUTBOX_QUEUE_URL:" in content
    assert "NotificationDLQVisibleAlarm:" in content
    assert "OutboxBacklogAgeAlarm:" in content
    assert "NotificationFailuresAlarm:" in content
    assert "HttpApi5xxAlarm:" in content
    assert "DeadlineProcessorErrorsAlarm:" in content
    assert "DeadlineProcessorLatencyAlarm:" in content
    assert "NightShieldOperationsDashboard:" in content
    assert "DeviceTokensTable:" in content
    assert "RegisterDevice:" in content
    assert "DeleteDevice:" in content
    assert "SnsFcmPlatformApplicationArn:" in content
    assert "EmailIndex" in content
    assert "ContactEmailIndex" in content
    assert "EmailProvider:" in content
    assert "SesFromAddress:" in content
    assert "ses:SendEmail" in content
