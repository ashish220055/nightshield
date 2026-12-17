# ADR 002: Notification Outbox Dispatch via SQS + DLQ and Deterministic IDs

- **Status:** Accepted (M0)
- **Context:** Deadline processing, escalation, and SOS must reliably notify verified contacts under at-least-once EventBridge Scheduler delivery and transient SNS/provider failures without dropping notifications or infinitely retrying poisoned payloads.
- **Decision:**
  1. Every externally visible notification first receives a deterministic `notification_id` (UUIDv5 derived from `event_id + recipient_contact_id + channel`) and is written to `NotificationOutbox` with `attribute_not_exists(notification_id)` in `PENDING` state.
  2. Enqueue dispatch work to Amazon SQS (`NotificationDispatchQueue`) backed by a Dead-Letter Queue (`NotificationDispatchDLQ`) with bounded `maxReceiveCount` and CloudWatch alarm on `ApproximateNumberOfMessagesVisible > 0` in the DLQ.
  3. Pair direct SQS enqueueing with a DynamoDB Stream / reconciliation safety path on `NotificationOutbox` so a crash between DynamoDB write and `sqs.send_message` cannot permanently orphan a `PENDING` outbox item.
  4. `OutboxDispatcherLambda` claims each record conditionally (`status == PENDING OR (status == FAILED AND retry_eligible)`) -> `SENDING` -> `SENT` / `FAILED`, returning SQS partial batch failures (`ReportBatchItemFailures`).
- **Consequences:**
  - Duplicate EventBridge or SQS deliveries never create duplicate outbox rows or duplicate sends after `SENT`.
  - Transient errors retry with SQS visibility backoff; permanent failures land in the DLQ with full observability.
  - External SMS/email still has at-least-once semantics if a provider accepts a request while the HTTP call times out; this ambiguity is recorded and documented.
