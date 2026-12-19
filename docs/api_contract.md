# NightShield API Contract & State Machine (Frozen M0)

> **Status:** Frozen for M0 (subject to explicit milestone-gated updates).
> **Base Path:** `/api/v1`
> **Auth:** Amazon Cognito JWT Authorizer on all routes except `/health/*` and `/public/shares/{token}`.
> **Timestamps:** All API timestamps are UTC ISO-8601 (`YYYY-MM-DDTHH:MM:SSZ`).

---

## 1. Conventions & Cross-Cutting Rules

### Authentication & Ownership
- Every authenticated route reads the caller identity (`user_id`) exclusively from validated Cognito JWT `claims.sub`.
- Any client-supplied `user_id` / `owner_id` field is rejected or ignored.
- Resource access (`GET/POST/PATCH/DELETE /journeys/{id}*`, `/contacts/{id}*`) enforces `resource.user_id == jwt.sub`. Unauthorized cross-user access returns `403` (or `404` when resource existence must not leak; policy is standardized to `404` for unknown/unowned IDs unless specified).

### Idempotency
- Mutating endpoints that create side effects (`POST /journeys`, `POST /journeys/{id}/sos`, `POST /journeys/{id}/shares`, `POST /journeys/{id}/safe-arrival`, `POST /journeys/{id}/cancel`, `POST /journeys/{id}/check-ins`) accept (and `POST /journeys` and `POST /journeys/{id}/sos` **require**) an `Idempotency-Key` HTTP header (UUIDv4 / max 128 chars).
- Scoped per `(user_id, operation, idempotency_key)` with a SHA-256 `request_hash` of the canonical JSON body:
  - Same key + same `request_hash` -> replay stored status code & response snapshot.
  - Same key + different `request_hash` -> `409 Conflict` (`IDEMPOTENCY_KEY_REUSED`).

### Standard Error Envelope
All non-2xx responses return:
```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Human-readable safe summary without secrets or stack traces.",
    "request_id": "req-01J...",
    "details": {}
  }
}
```
Standard codes: `UNAUTHORIZED` (401), `FORBIDDEN` (403), `NOT_FOUND` (404), `CONFLICT` (409), `INVALID_STATE_TRANSITION` (409), `ACTIVE_JOURNEY_EXISTS` (409), `IDEMPOTENCY_KEY_REUSED` (409), `VALIDATION_ERROR` (422), `RATE_LIMITED` (429), `INTERNAL_ERROR` (500), `SERVICE_UNAVAILABLE` (503).

---

## 2. Frozen Journey State Machine

Allowed states: `DRAFT`, `ACTIVE`, `OVERDUE`, `ESCALATING`, `SAFE`, `CANCELLED`, `EXPIRED`.

Terminal states: `SAFE`, `CANCELLED`, `EXPIRED` (no further transitions allowed; clear `Users.active_journey_id`).

### Allowed Transitions
| From | Event / Action | To | Version Increment | Guard / Side Effects |
| :--- | :--- | :--- | :--- | :--- |
| `DRAFT` | `start` | `ACTIVE` | `+1` | User has no other active journey (`Users.active_journey_id` unset); creates first `PENDING` check-in + schedules reminder/deadline. |
| `DRAFT` | `cancel` | `CANCELLED` | `+1` | Cancels an unstarted draft journey; does not modify `Users.active_journey_id`. |
| `ACTIVE` | `checkin_confirmed` | `ACTIVE` | `+1` | Current check-in is `PENDING`; marks check-in `CONFIRMED`, creates next check-in + schedules. |
| `ACTIVE` | `deadline_missed` | `OVERDUE` | `+1` | Expected version & `PENDING` check-in match; marks check-in `MISSED`; writes reminder outbox record to traveller / schedules escalation grace deadline. |
| `ACTIVE` | `sos` | `ESCALATING` | `+1` | Requires explicit SOS confirmation flag; sets `escalation_level = 1`; writes immediate SOS outbox notifications to verified contacts + audit event. |
| `ACTIVE` | `safe_arrival` | `SAFE` | `+1` | Marks pending check-in `CANCELLED`; clears `Users.active_journey_id`; best-effort schedule cleanup; revokes active share links if policy specifies. |
| `ACTIVE` | `cancel` | `CANCELLED` | `+1` | Marks pending check-in `CANCELLED`; clears `Users.active_journey_id`; best-effort schedule cleanup. |
| `OVERDUE` | `checkin_confirmed` | `ACTIVE` | `+1` | Traveller responds within escalation policy; schedules next check-in. |
| `OVERDUE` | `escalate` | `ESCALATING` | `+1` | Grace period elapsed without check-in; sets `escalation_level = 1`; writes missed check-in notification outbox records to verified contacts (non-alarmist wording). |
| `OVERDUE` | `sos` | `ESCALATING` | `+1` | Immediate SOS outbox notifications to verified contacts. |
| `OVERDUE` | `safe_arrival` | `SAFE` | `+1` | Terminal cleanup. |
| `OVERDUE` | `cancel` | `CANCELLED` | `+1` | Terminal cleanup. |
| `ESCALATING` | `checkin_confirmed` | `ACTIVE` | `+1` | Resumes `ACTIVE` journey; resets `escalation_level = 0`; sends follow-up "traveller checked in / okay" notice if contacts were previously notified. |
| `ESCALATING` | `escalation_step` | `ESCALATING` | `+1` | Advances `escalation_level` up to configured `max_escalation_level` (default `3`), queuing next stage notifications. |
| `ESCALATING` | `safe_arrival` | `SAFE` | `+1` | Terminal cleanup; sends "traveller marked safe" resolution notice to previously notified contacts. |
| `ESCALATING` | `cancel` | `CANCELLED` | `+1` | Authorized cancellation / false-alarm cancellation (`reason` optional); sends "false alarm / journey cancelled" resolution notice if contacts were notified. |
| `ACTIVE` / `OVERDUE` / `ESCALATING` | `expire` | `EXPIRED` | `+1` | Triggered only after `max_escalation_level` exhausted + retention window elapsed; clears `Users.active_journey_id`. |

Every state transition appends an immutable record to `JourneyEvents`.

---

## 3. Endpoint Specifications

### Health (Public)
- **`GET /api/v1/health/live`** -> `200 OK`: `{ "status": "ok", "service": "nightshield-api", "timestamp": "..." }`
- **`GET /api/v1/health/ready`** -> `200 OK` / `503`: verifies DynamoDB / dependencies are reachable.

### Identity, Profile & Push Devices (JWT Required)
- **`GET /api/v1/me`**
  - `200 OK`: `{ "user_id", "display_name", "email", "phone_e164", "timezone", "preferences", "active_journey_id", "created_at", "updated_at" }`
- **`PATCH /api/v1/me`**
  - Body: `{ "display_name"?, "phone_e164"?, "timezone"?, "preferences"? }` (validated IANA timezone & E.164 phone).
  - `200 OK`: updated profile.
- **`POST /api/v1/me/devices`** (M9.5 Android FCM)
  - Body: `{ "device_id": "<uuid>", "platform": "ANDROID", "fcm_token": "<token>", "app_version"?: "0.1.0" }`
  - Creates or refreshes an AWS SNS Platform Endpoint for `(user_id, device_id)` in `DeviceTokens`.
  - `200 OK`: `{ "device_id", "platform", "enabled": true, "updated_at" }` (never echoes raw `fcm_token` or `endpoint_arn`).
- **`DELETE /api/v1/me/devices/{deviceId}`** (M9.5 Android FCM)
  - Deregisters and disables `(user_id, deviceId)` on sign-out and cleans up the SNS endpoint best-effort.
  - `200 OK`: `{ "device_id", "deleted": true }`.

### Trusted Contacts (JWT Required)
- **`GET /api/v1/contacts`** -> `200 OK`: `{ "items": [ { "contact_id", "name", "phone_e164", "email", "relationship", "verification_status", "verified_at", "notification_channels", "app_push_linked", "created_at", "updated_at" } ] }`
- **`POST /api/v1/contacts`**
  - Body: `{ "name", "phone_e164"?, "email"?, "relationship"?, "notification_channels": ["SMS"|"EMAIL"|"PUSH"] }` (`email` is required when `"EMAIL"` or `"PUSH"` is selected; never reveals whether `email` has an existing NightShield account).
  - Creates contact as `PENDING` verification, generates 6-digit OTP (stored as SHA-256 hash + 15-minute TTL), dispatches challenge via `ContactVerificationAdapter` (`mock` in dev/demo, Amazon SES when `EMAIL_PROVIDER=ses`).
  - `201 Created`: contact summary (never returns raw OTP or `linked_user_id`).
- **`POST /api/v1/contacts/{id}/verify`**
  - Body: `{ "code": "123456" }`
  - Enforces expiry (`expires_at_epoch`) and max 5 failed attempts; replay of already-used code fails. If the verified email matches an existing NightShield user, links `linked_user_id` and enables `"PUSH"` channel automatically.
  - `200 OK`: updated contact with `verification_status: "VERIFIED"`.
- **`GET /api/v1/contacts/invites`** (M11 App-to-App Contact Invites)
  - Lists `PENDING` / `VERIFIED` contact invitations addressed to the caller's verified Cognito JWT `email`.
  - `200 OK`: `{ "items": [ { "owner_user_id", "contact_id", "traveller_display_name", "relationship", "verification_status", "notification_channels", "created_at" } ] }`.
- **`POST /api/v1/contacts/invites/{ownerUserId}/{contactId}/accept`** (M11)
  - Authorizes caller by matching Cognito JWT `email` against `contact.email`, links `linked_user_id = caller.user_id`, transitions `PENDING -> VERIFIED`, ensures `"PUSH"` is enabled, and returns `{ "owner_user_id", "contact_id", "verification_status": "VERIFIED", "app_push_linked": true }`.
- **`POST /api/v1/contacts/invites/{ownerUserId}/{contactId}/decline`** (M11)
  - Authorizes caller by matching Cognito JWT `email` and sets `verification_status = "REVOKED"` (clearing `linked_user_id`).
- **`DELETE /api/v1/contacts/{id}`**
  - `200 OK` / `204 No Content`. Rejects if contact is the sole verified contact on a currently `ACTIVE`/`OVERDUE`/`ESCALATING` journey (`409 CONFLICT`).

### Journeys (JWT Required)
- **`POST /api/v1/journeys`** (Requires `Idempotency-Key`)
  - Body:
    ```json
    {
      "origin_label": "Office",
      "destination_label": "Home - Indiranagar",
      "expected_arrival_at": "2026-12-17T18:30:00Z",
      "checkin_interval_seconds": 900,
      "grace_period_seconds": 180,
      "contact_ids": ["uuid-1"],
      "location_sharing_enabled": false,
      "start_immediately": true
    }
    ```
  - Validates `contact_ids` belong to caller and at least one is `VERIFIED`. Enforces `checkin_interval_seconds` bounds (e.g. `60..7200`) and `grace_period_seconds` (`60..1800`).
  - `201 Created`: full journey + initial check-in info.
- **`GET /api/v1/journeys`** -> `200 OK`: paginated list sorted newest-first (`limit`, `next_token`).
- **`GET /api/v1/journeys/{id}`** -> `200 OK`: journey details + `current_checkin` summary (`checkin_id`, `status`, `due_at`, `reminder_at`, `sequence`).
- **`POST /api/v1/journeys/{id}/start`** -> `200 OK`: transitions `DRAFT -> ACTIVE`.
- **`POST /api/v1/journeys/{id}/check-ins`**
  - Body: `{ "checkin_id"?: "..." }` (defaults to `current_checkin_id`).
  - Idempotent on `PENDING -> CONFIRMED`; duplicate confirmation of same `checkin_id` returns `200 OK` with current state without creating extra check-ins.
- **`POST /api/v1/journeys/{id}/safe-arrival`** -> `200 OK`: transitions to `SAFE`.
- **`POST /api/v1/journeys/{id}/cancel`**
  - Body: `{ "reason"?: "False alarm / plans changed" }`
  - `200 OK`: transitions to `CANCELLED`.
- **`POST /api/v1/journeys/{id}/sos`** (Requires `Idempotency-Key`)
  - Body: `{ "confirmed": true, "note"?: "Optional short context" }` (`confirmed` must equal `true`).
  - `200 OK`: transitions to `ESCALATING`, creates immediate SOS outbox items for verified journey contacts.
- **`POST /api/v1/journeys/{id}/location`** (M7, extended M9.5)
  - Body: `{ "latitude": 12.9716, "longitude": 77.5946, "accuracy_meters": 18, "recorded_at": "...", "source"?: "PWA" | "ANDROID" }` (`source` defaults to `"PWA"` for backward compatibility).
  - Rejected with `409` unless journey is non-terminal AND `location_sharing_enabled == true`. Rate-limited (min 15s between accepted points).
- **`PATCH /api/v1/journeys/{id}/location-consent`** (M7)
  - Body: `{ "enabled": true | false }`
  - Explicitly enables or revokes location sharing for a non-terminal journey; disabling immediately stops ingestion and hides location on public share views.
- **`POST /api/v1/journeys/{id}/shares`**
  - Body: `{ "expires_in_seconds": 3600, "include_location": false, "include_destination": true }`
  - Generates 256-bit `secrets.token_urlsafe(32)`, stores SHA-256 `token_hash` only, returns raw `share_url` / `token` **once** in `201 Created` response.
- **`GET /api/v1/journeys/{id}/shares`**
  - `200 OK`: lists share metadata (`share_id`, `permissions`, `expires_at`, `revoked`, `created_at`) — never returns raw token or `token_hash`.
- **`DELETE /api/v1/journeys/{id}/shares/{shareId}`**
  - `200 OK`: sets `revoked = true` immediately and logs `SHARE_REVOKED`.
- **`GET /api/v1/journeys/{id}/events`**
  - `200 OK`: timeline of sanitized `JourneyEvents` for the journey.
- **`GET /api/v1/journeys/{id}/notifications`**
  - `200 OK`: sanitized `NotificationOutbox` delivery history for the journey (status, channel, template key, attempt count, provider message ID; never returns phone numbers or emails).

### Public Trusted-Contact Share View (No Auth; Rate-Limited)
- **`GET /api/v1/public/shares/{token}`**
  - Hashes `token` with SHA-256 and looks up `ShareLinks`.
  - Rejects with `404` if missing, `revoked == true`, or `now_epoch >= expires_at_epoch` (explicit check regardless of DynamoDB TTL).
  - Returns **only allowlisted fields**:
    ```json
    {
      "status": "OVERDUE",
      "status_message": "Traveller missed a scheduled check-in. NightShield is attempting to reach them.",
      "destination_label": "Home - Indiranagar",
      "started_at": "2026-12-17T17:30:00Z",
      "expected_arrival_at": "2026-12-17T18:30:00Z",
      "next_checkin_due_at": "2026-12-17T17:45:00Z",
      "last_updated_at": "2026-12-17T17:46:10Z",
      "location": {
        "latitude": 12.9716,
        "longitude": 77.5946,
        "accuracy_meters": 18,
        "recorded_at": "2026-12-17T17:40:00Z",
        "is_stale": false
      }
    }
    ```
  - `destination_label` and `location` are included **only** when permitted by `ShareLinks.permissions` and active journey consent. Never returns `user_id`, `journey_id`, `share_id`, phone numbers, emails, or contact lists.
