# NightShield Threat Model Draft (Frozen M0)

> **Scope:** Traveller PWA, Public Share View, API Gateway HTTP API, Cognito, Python Lambdas, DynamoDB, EventBridge Scheduler, SQS/DLQ, and SNS/Mock Notification pipeline.

---

## 1. Security Objectives
1. Only an authenticated traveller can create, view, modify, or cancel their own journeys and contacts.
2. Only verified trusted contacts can receive automated escalation or SOS notifications.
3. Public share links expose minimal, explicitly consented journey state and can be revoked immediately.
4. No raw share tokens, phone numbers, email addresses, or precise coordinates appear in logs, metrics, or public error responses.
5. Stale, replayed, or duplicated scheduler/queue events cannot corrupt journey state or spam contacts.

---

## 2. STRIDE & Abuse-Case Matrix

| ID | Threat / Abuse Case | Category | Impact | Mitigation (Architectural & Code) | Milestone |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **T-01** | **IDOR / Cross-user access:** Attacker passes another user's `journey_id` or `contact_id`. | Information Disclosure / Tampering | High | Derive `user_id` strictly from Cognito JWT `sub`; enforce `item.user_id == caller_sub` in service/repository layer. Return `404` on unowned resources. | M2–M4 |
| **T-02** | **SMS / Email Harassment via Unverified Contacts:** Attacker adds a victim's phone/email and triggers repeated escalations or SOS. | Abuse / Cost DoS | High | Mandatory destination verification via expiring hashed OTP + attempt limit (`PENDING` contacts cannot be attached to journeys or notified). Keep real SMS disabled by default. | M3, M6 |
| **T-03** | **Share Token Guessing or Post-Revocation Access:** Attacker brute-forces `/public/shares/{token}` or uses a revoked/expired link before DynamoDB TTL runs. | Information Disclosure | High | 256-bit CSPRNG token (`secrets.token_urlsafe(32)`); store SHA-256 hash only; enforce `revoked == false` and `now < expires_at_epoch` in application code; API Gateway route throttling. | M7 |
| **T-04** | **PII / Coordinate Leakage in Logs or Public Endpoints:** Precise GPS coordinates, phone numbers, or raw tokens logged to CloudWatch or returned on `/public/shares/{token}`. | Information Disclosure | High | Strict public response serializer allowlist; structured logger redaction filter stripping `token`, `phone_e164`, `email`, `latitude`, `longitude`; no `journey_id` in public responses. | M2, M7, M9 |
| **T-05** | **Stale or Duplicate Scheduler Events:** EventBridge Scheduler delivers a reminder/deadline twice or fires for an already-confirmed/safe journey. | Tampering / False Escalation | High | Payload includes `expected_journey_version` & `checkin_id`; DynamoDB conditional update checks `status`, `version`, and `checkin.status == PENDING`. Stale events exit cleanly and increment `StaleSchedulerEventsIgnored`. | M5 |
| **T-06** | **Duplicate Journey / Duplicate SOS / Duplicate SMS:** Network retry on mobile triggers duplicate `POST /journeys`, `POST /sos`, or SQS redelivery sends duplicate SMS. | Tampering / Repudiation | Medium–High | Required `Idempotency-Key` with payload hash check in `IdempotencyRecords`; deterministic `notification_id` conditional write in `NotificationOutbox`; atomic `PENDING -> SENDING` claim. | M4, M6 |
| **T-07** | **Accidental SOS Activation:** User taps SOS accidentally on mobile screen. | Usability / False Alarm | Medium | Explicit two-step SOS confirmation UI + backend `confirmed: true` validation + false-alarm cancellation flow that sends clear follow-up notice. | M8 |
| **T-08** | **Location Spoofing or Post-Consent Ingestion:** Malicious client sends impossible coordinates, floods `/location`, or keeps sending after consent disabled / journey ended. | Tampering / Cost | Medium | Validate lat/lng bounds, accuracy, and server-side timestamps; reject if journey terminal or `location_sharing_enabled == false`; per-journey update rate limit; 24–72h TTL on `JourneyLocations`. | M7 |
| **T-09** | **Credential / Secret Exposure in Frontend or Git:** AWS keys or tokens committed or bundled into Vite build. | Elevation of Privilege | Critical | `.gitignore` blocks `.env*`; Cognito public client uses OAuth/PKCE or standard user-pool app client with no static AWS IAM credentials in frontend; CI secret scanning in M9. | M1, M9 |
| **T-10** | **Cloud Cost / SMS Spend Exhaustion:** Bug or abuse loop triggers high SMS or Lambda volume. | Denial of Wallet | High | Mock provider by default; SNS monthly spend cap; AWS Budget alerts; API Gateway rate/burst limits; DLQ isolation (`maxReceiveCount`) so failing messages don't loop infinitely. | M2, M6, M9 |

---

## 3. Non-Goals & Residual Risks (Disclosed in UI & Docs)
- **Browser background GPS / timer suspension:** Mobile OSes suspend PWAs when locked; NightShield relies on server-side EventBridge schedules for check-in deadlines and clearly marks stale locations.
- **No direct emergency dispatch:** NightShield notifies user-designated verified contacts only and does not replace `112` / `911` / local emergency services.
- **At-least-once external delivery:** Provider timeouts can create delivery ambiguity; NightShield minimizes duplicates via deterministic IDs and outbox state tracking, without claiming impossible exactly-once SMS guarantees.
