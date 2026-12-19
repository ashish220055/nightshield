# NightShield Database Design

## 1. Data-store strategy

Use Amazon DynamoDB. Prefer separate tables for the first implementation
because the project is a learning, hackathon and interview artifact:
clear access patterns and independently understandable entities are more
valuable than prematurely optimizing into a complex single-table design.

Use on-demand capacity initially. Add point-in-time recovery in
staging/production. All timestamps are UTC ISO-8601 strings unless a
numeric epoch is explicitly needed for TTL or ordering.

Recommended tables: 1. `Users` 2. `TrustedContacts` 3. `Journeys` 4.
`CheckIns` 5. `ShareLinks` 6. `NotificationOutbox` 7. `JourneyEvents` 8.
`JourneyLocations` (optional, enable only when location sharing is
implemented) 9. `IdempotencyRecords` (or a shared idempotency table)

Every table should have encryption at rest. Define TTL attributes only
where expiry semantics are appropriate.

## 2. Users

**Partition key:** `user_id` (Cognito `sub`).  
**GSI1 (`EmailIndex`):** `email` (partition) — used strictly for consent-gated contact linking and verification; never exposed for unconsented account enumeration.

  Attribute        Type     Notes
  ---------------- -------- ---------------------------------------
  `user_id`        string   Cognito subject; primary key
  `display_name`   string   User-visible name
  `email`          string   Avoid returning unless needed
  `phone_e164`     string   Optional; protect as personal data
  `timezone`       string   IANA timezone
  `preferences`    map      Reminder and notification preferences
  `active_journey_id` string Optional; atomic single-active-journey guard
  `created_at`     string   UTC
  `updated_at`     string   UTC

Cognito remains the identity provider. Do not store passwords in
DynamoDB.

## 3. TrustedContacts

**Partition key:** `user_id`\
**Sort key:** `contact_id`\
**GSI1 (`ContactEmailIndex`):** `email` (partition) + `created_at` (sort) — used to list incoming trusted-contact invitations for the authenticated caller's verified `email`.

  Attribute                 Type     Notes
  ------------------------- -------- ----------------------------------
  `user_id`                 string   Owner
  `contact_id`              string   UUID
  `name`                    string   Display name
  `phone_e164`              string   Required for SMS
  `email`                   string   Required for EMAIL / PUSH invite
  `relationship`            string   Optional label
  `verification_status`     string   `PENDING`, `VERIFIED`, `REVOKED`
  `verified_at`             string   Optional
  `linked_user_id`          string   Optional Cognito `sub` (set only on explicit OTP verify or invite accept)
  `notification_channels`   list     `SMS`, `EMAIL`, `PUSH`
  `created_at`              string   UTC
  `updated_at`              string   UTC

Only verified contacts should receive automated escalation
notifications. Verification must prove control of the destination
address/number. Do not let a user silently add an arbitrary number and
send repeated messages to it.

## 4. Journeys

**Partition key:** `journey_id`\
**GSI1:** `user_id` (partition) + `created_at` (sort)\
**GSI2:** `user_id` (partition) + `status` (sort) --- optional if active
journeys are queried frequently.

  Attribute                    Type      Notes
  ---------------------------- --------- -------------------------------------------------
  `journey_id`                 string    UUID
  `user_id`                    string    Cognito subject; owner
  `status`                     string    Journey state machine
  `origin_label`               string    Optional
  `destination_label`          string    Required display label
  `destination_lat`            number    Optional; collect only if needed
  `destination_lng`            number    Optional; collect only if needed
  `started_at`                 string    UTC
  `expected_arrival_at`        string    UTC
  `checkin_interval_seconds`   number    Configured interval
  `grace_period_seconds`       number    Configured grace period
  `next_checkin_due_at`        string    UTC
  `current_checkin_id`         string    Active check-in
  `escalation_level`           number    Current policy stage
  `location_sharing_enabled`   boolean   Explicit consent
  `share_expires_at`           string    Optional
  `version`                    number    Optimistic concurrency / stale-event protection
  `created_at`                 string    UTC
  `updated_at`                 string    UTC
  `completed_at`               string    Optional
  `cancelled_at`               string    Optional

Do not store a full route polyline in the journey item. Store location
samples separately if needed.

### Journey access patterns

-   Get journey by `journey_id`.
-   List journeys for a user by GSI1, newest first.
-   List active journeys by user/status using GSI2 if required.
-   Authorize every read by comparing stored `user_id` to Cognito `sub`.

## 5. CheckIns

**Partition key:** `journey_id`\
**Sort key:** `checkin_id` (sortable timestamp + UUID, or a sortable
ULID).

  Attribute           Type     Notes
  ------------------- -------- -----------------------------------------------
  `journey_id`        string   Parent journey
  `checkin_id`        string   Unique ID
  `sequence`          number   Monotonically increasing per journey
  `status`            string   `PENDING`, `CONFIRMED`, `MISSED`, `CANCELLED`
  `due_at`            string   UTC
  `reminder_at`       string   UTC
  `confirmed_at`      string   Optional
  `source`            string   `APP`, `SOS`, `SYSTEM`
  `scheduler_name`    string   Internal scheduler reference
  `journey_version`   number   Version when created
  `created_at`        string   UTC

Use conditional updates so a check-in can transition from `PENDING` only
once. A duplicate confirmation returns the already-confirmed result
rather than creating another event.

## 6. ShareLinks

**Partition key:** `token_hash`\
**GSI:** `journey_id` (partition) + `created_at` (sort), if
listing/revocation by journey is needed.

  Attribute            Type      Notes
  -------------------- --------- -----------------------------------------
  `token_hash`         string    SHA-256/HMAC hash of high-entropy token
  `share_id`           string    UUID
  `journey_id`         string    Parent journey
  `owner_user_id`      string    Owner
  `permissions`        map       Explicit allowlist
  `expires_at_epoch`   number    DynamoDB TTL
  `revoked`            boolean   Immediate revocation flag
  `created_at`         string    UTC
  `last_accessed_at`   string    Optional; avoid excessive tracking

Generate at least 256 bits of cryptographically secure random token
entropy. Store only its hash. TTL deletion is asynchronous, so the
public API must also check `expires_at_epoch` and `revoked` on every
request.

## 7. NotificationOutbox

**Partition key:** `notification_id`\
**GSI:** `status` (partition) + `created_at` (sort), or a sharded queue
index if volume grows.

  ------------------------------------------------------------------------
  Attribute                Type                    Notes
  ------------------------ ----------------------- -----------------------
  `notification_id`        string                  Deterministic UUID
                                                   derived from event +
                                                   recipient + channel

  `journey_id`             string                  Parent journey

  `event_id`               string                  Source event

  `recipient_contact_id`   string                  Trusted contact

  `channel`                string                  `SMS`, `EMAIL`, or `PUSH`

  `template_key`           string                  Approved template
                                                   identifier

  `payload`                map                     Minimal required
                                                   message data

  `status`                 string                  `PENDING`, `SENDING`,
                                                   `SENT`, `FAILED`

  `attempt_count`          number                  Retry count

  `next_attempt_at`        string                  Optional

  `provider_message_id`    string                  Optional

  `last_error_code`        string                  Sanitized code only

  `created_at`             string                  UTC

  `updated_at`             string                  UTC
  ------------------------------------------------------------------------

Never put raw share tokens into logs or generic notification payloads.
If a share URL must be sent, generate it carefully and treat it as a
bearer credential.

## 8. JourneyLocations (optional feature)

**Partition key:** `journey_id`\
**Sort key:** `recorded_at#sequence`

  Attribute                Type     Notes
  ------------------------ -------- ---------------------------
  `journey_id`             string   Parent
  `recorded_at#sequence`   string   Sortable key
  `latitude`               number   Validate range
  `longitude`              number   Validate range
  `accuracy_meters`        number   Browser-provided accuracy
  `recorded_at`            string   Device time
  `received_at`            string   Server time
  `source`                 string   `PWA` or `ANDROID`
  `expires_at_epoch`       number   TTL / retention

Reject impossible coordinates, excessive update rates, stale/future
timestamps and updates for journeys without active location consent. Do
not treat device timestamps as authoritative. Define a short retention
period and a user-facing deletion policy before enabling this table.

## 9. IdempotencyRecords

**Partition key:** `idempotency_key`

  Attribute             Type     Notes
  --------------------- -------- -----------------------------------------
  `idempotency_key`     string   Client key scoped to user + operation
  `user_id`             string   Owner
  `operation`           string   Endpoint/action
  `request_hash`        string   Detect key reuse with different payload
  `response_snapshot`   map      Optional safe replay response
  `created_at`          string   UTC
  `expires_at_epoch`    number   TTL

Require idempotency keys for journey creation, SOS and other actions
where retries could cause duplicate side effects. Same key + same
payload replays the prior result; same key + different payload returns
conflict.

## 10. JourneyEvents

**Partition key:** `journey_id`  
**Sort key:** `occurred_at#event_id` (UTC ISO-8601 timestamp + UUID/ULID)

  Attribute       Type     Notes
  --------------- -------- ---------------------------------------------------
  `journey_id`    string   Parent journey
  `occurred_at#event_id` string Sortable audit key
  `event_id`      string   Unique UUID
  `event_type`    string   e.g. `JOURNEY_CREATED`, `CHECKIN_CONFIRMED`, `CHECKIN_MISSED`, `ESCALATION_TRIGGERED`, `SOS_TRIGGERED`, `FALSE_ALARM_CANCELLED`, `SHARE_CREATED`, `SHARE_REVOKED`, `SAFE_ARRIVAL`, `JOURNEY_CANCELLED`
  `actor_type`    string   `TRAVELLER`, `SYSTEM`, `SCHEDULER`
  `summary`       string   Sanitized human-readable summary (no PII/coordinates/tokens)
  `metadata`      map      Allowlisted non-sensitive context (e.g. `version`, `escalation_level`)
  `occurred_at`   string   UTC ISO-8601

Never store raw share tokens, precise coordinates, phone numbers, or email addresses inside `JourneyEvents`.

## 10A. DeviceTokens (Multi-Device Android FCM Push)

**Partition key:** `user_id`  
**Sort key:** `device_id` (client-generated stable installation UUID)

  Attribute             Type     Notes
  --------------------- -------- ---------------------------------------------------
  `user_id`             string   Cognito `sub`
  `device_id`           string   Unique device installation ID
  `platform`            string   `ANDROID`
  `push_provider`       string   `FCM`
  `endpoint_arn`        string   AWS SNS Platform Endpoint ARN (never exposed in API)
  `token_fingerprint`   string   SHA-256 prefix/hash for audit without logging raw token
  `enabled`             boolean  Disabled on `EndpointDisabled`, expiry, or logout
  `app_version`         string   Optional client version
  `created_at`          string   UTC ISO-8601
  `updated_at`          string   UTC ISO-8601
  `last_seen_at`        string   UTC ISO-8601

Never log raw FCM registration tokens or SNS endpoint ARNs in application logs. Support multiple active devices per user and delete/disable endpoints cleanly on logout or invalid-token errors (`EndpointDisabled` / `InvalidParameter`).

## 11. EventBridge Scheduler records

EventBridge Scheduler is the timing engine; it is not the source of
truth. Store schedule names/ARNs on the corresponding check-in or
journey record for cleanup and observability. A scheduled event should
contain only: - `event_id` - `journey_id` - `checkin_id` -
`expected_journey_version` - `event_type` - `scheduled_for`

Never trust event payload status without re-reading DynamoDB.

## 12. Atomicity and conditional-write rules

Use DynamoDB conditional expressions / transactions for: - Starting a
journey only when the user has no other active journey (enforce via a
`TransactWriteItems` conditional update on `Users.active_journey_id` and
`Journeys` item creation). - Confirming only a pending check-in. - Marking a deadline missed only if the journey is
still active, the check-in is pending and the version matches. -
Creating one notification record per deterministic notification ID. -
Claiming an outbox item only if it is pending or eligible for retry. -
Revoking a share link. - Incrementing journey version on state-changing
actions.

DynamoDB TTL is cleanup, not authorization. Expiry checks belong in
application code.

## 13. Retention and privacy

-   Keep journey history only as long as the product needs and tells
    users.
-   Make location collection opt-in and separate from journey creation.
-   Expire share links automatically and allow immediate revocation.
-   Provide account/data deletion workflow.
-   Avoid storing location when a destination label is sufficient.
-   Never log phone numbers, email addresses, raw share tokens or
    precise coordinates.
