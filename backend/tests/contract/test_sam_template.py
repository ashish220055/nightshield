"""Contract tests validating infra/template.yaml security and cost guardrails."""

from __future__ import annotations

import re
from pathlib import Path

TEMPLATE_PATH = Path(__file__).resolve().parents[3] / "infra" / "template.yaml"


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
