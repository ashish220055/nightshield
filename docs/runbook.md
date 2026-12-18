# NightShield Operational & Incident Response Runbook

> **Audience:** Developers / Operators managing NightShield deployments (`ap-southeast-2` active project default)
> **Related IaC:** [infra/template.yaml](../infra/template.yaml)

---

## 1. Operational Dashboard & Alarms Overview

NightShield deploys a CloudWatch dashboard (`nightshield-<env>-operations`) and 6 alarms (within the CloudWatch free tier of 10 standard alarms/month):

| Alarm Name | Metric & Condition | Severity | Immediate Action |
| :--- | :--- | :--- | :--- |
| `nightshield-<env>-dlq-visible` | `AWS/SQS` `ApproximateNumberOfMessagesVisible >= 1` on `NotificationDispatchDLQ` | High | Inspect failed notification item(s) and CloudWatch logs, resolve root cause, replay message (Section 2). |
| `nightshield-<env>-outbox-backlog-age` | `AWS/SQS` `ApproximateAgeOfOldestMessage >= 120s` | Medium | Check `OutboxDispatcherFunction` logs/throttles and upstream SNS/provider latency. |
| `nightshield-<env>-notification-failures` | `NightShield/<env>` `NotificationsFailed >= 3` (5m) | High | Inspect `OutboxDispatcherLogGroup` (`last_error_code`, `request_id`), verify `NotificationProvider` & SMS spend limits. |
| `nightshield-<env>-http-api-5xx` | `AWS/ApiGateway` `5xx >= 5` (5m) | High | Check API Lambda LogGroups (`journeys`, `contacts`, `public-shares`, `me`) using `request_id`. |
| `nightshield-<env>-deadline-processor-errors` | `AWS/Lambda` `Errors >= 1` on `DeadlineProcessorFunction` | High | Inspect `DeadlineProcessorLogGroup` (`journey_id`, `event_id`) and DynamoDB health/throttling. |
| `nightshield-<env>-deadline-processor-p95-latency` | `AWS/Lambda` `Duration p95 >= 5000ms` | Medium | Check DynamoDB latency/throttling metrics and cold-start / downstream EventBridge latency. |

---

## 2. Recovering Failed Notifications in the DLQ

When `NotificationDispatchQueue` exhausts `maxReceiveCount: 3`, SQS moves the message to `NotificationDispatchDLQ` and `NotificationDLQVisibleAlarm` fires.

1. **Correlate failure:**
   - Read the SQS DLQ message body (`{"notification_id": "<uuid>"}`) without deleting it yet.
   - Query DynamoDB `NotificationOutboxTable` by `notification_id` to inspect `status`, `attempt_count`, `journey_id`, and `last_error_code`.
   - Search CloudWatch Logs (`/aws/lambda/nightshield-<env>-outbox-dispatcher`) by `notification_id`.
2. **Verify journey state before replay:**
   - Inspect `JourneysTable` for `journey_id`. If the traveller already reached `SAFE` or `CANCELLED`, **do not** replay an outdated `ESCALATION_MISSED_CHECKIN` or `SOS_ALERT`—confirm resolution notices (`ESCALATION_FOLLOWUP_OKAY` / `ESCALATION_FALSE_ALARM`) succeeded instead.
3. **Replay safely after root cause fix:**
   - If the failure was transient (e.g., provider outage) and the record is in `FAILED` / `PENDING`, reset `status` to `PENDING` (clearing `attempt_count` only if approved by operator) or re-drive the message from `NotificationDispatchDLQ` back to `NotificationDispatchQueue` via AWS SQS StartMessageMoveTask (`redrive`).
   - `OutboxDispatcherFunction` uses conditional `claim_for_sending` and batch item failure isolation (`batchItemFailures`) so healthy batch items are not duplicated.

---

## 3. Emergency Kill-Switch for Real SMS Spend

If `EnableRealSms=true` was enabled in a non-local stack and unexpected volume occurs:
1. Immediately redeploy or update Lambda environment variables / SAM parameters setting:
   - `EnableRealSms=false`
   - `NotificationProvider=mock`
2. Verify `OutboxDispatcherFunction` returns to mock delivery with zero SNS SMS API calls.
3. Audit `JourneyEvents` (`SOS_TRIGGERED`, `ESCALATION_STEP`) and API Gateway request metrics for abuse patterns.

---

## 4. Resolving Stuck Escalation or Compromised Share Links

- **Stuck `ACTIVE`/`OVERDUE`/`ESCALATING` journey:**
  - Normally resolved by the traveller tapping **Mark Safe Arrival** (`SAFE`) or **Cancel False Alarm** (`CANCELLED`). Both perform atomic conditional DynamoDB transitions releasing `Users.active_journey_id` even if EventBridge `DeleteSchedule` fails (verified in `test_failure_injection.py`). Subsequent stale scheduler events ignore the closed journey via version/state checks.
- **Compromised temporary share URL (`/share/<token>`):**
  - Owner calls `DELETE /api/v1/journeys/{id}/shares/{shareId}` (or clicks **Revoke** in Journey Details). `ShareLinks.revoked = true` takes effect immediately with consistent reads, returning `404` on `/api/v1/public/shares/{token}` prior to DynamoDB TTL sweep.
  - Operator emergency revocation: set `revoked = true` on the matching `ShareLinks` item by `token_hash` (never log or share raw tokens).
