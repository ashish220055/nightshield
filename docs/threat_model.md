# NightShield Threat Model (Finalized M9)

> **Status:** Finalized & verified in Milestone 9
> **Scope:** Traveller PWA, Native Android App (`mobile/`), Public Share View, API Gateway HTTP API, Cognito, Python 3.12 Lambdas, DynamoDB (incl. `DeviceTokens`), EventBridge Scheduler, SQS/DLQ, SNS (SMS/Email + FCM Mobile Push), and CloudWatch Observability.

---

## 1. Security Objectives
1. Only an authenticated traveller can create, view, modify, or cancel their own journeys and contacts.
2. Only verified trusted contacts can receive automated escalation or SOS notifications.
3. Public share links expose minimal, explicitly consented journey state and can be revoked immediately.
4. No raw share tokens, phone numbers, email addresses, free-form notes, or precise coordinates appear in logs, metrics, or public error responses.
5. Stale, replayed, or duplicated scheduler/queue events cannot corrupt journey state or spam contacts.

---

## 2. STRIDE & Abuse-Case Matrix (Verified Controls)

| ID | Threat / Abuse Case | Category | Impact | Implemented Mitigation & Verification Evidence | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **T-01** | **IDOR / Cross-user access:** Attacker passes another user's `journey_id`, `contact_id`, or spoofs `user_id` in JSON body. | Information Disclosure / Tampering | High | `extract_authenticated_user` derives identity strictly from Cognito JWT `claims.sub`; services enforce `resource.user_id == caller_sub` and return `404`. Verified across all routes in `backend/tests/security/test_authorization_audit.py`. | Mitigated & Tested |
| **T-02** | **SMS / Email Harassment via Unverified Contacts:** Attacker attaches victim's contact and triggers alerts. | Abuse / Cost DoS | High | Mandatory 6-digit OTP verification (SHA-256 hash stored, 15-min TTL, max 5 failed attempts). Unverified contacts rejected (`409 UNVERIFIED_CONTACT`). Real SMS disabled (`ENABLE_REAL_SMS=false`) in local/CI. Tested in `test_contact_service.py` and `test_config.py`. | Mitigated & Tested |
| **T-03** | **Share Token Guessing or Post-Revocation Access:** Brute-forcing `/public/shares/{token}` or reading expired/revoked shares before DynamoDB TTL runs. | Information Disclosure | High | `secrets.token_urlsafe(32)` (256-bit); SHA-256 `token_hash` persisted only; `revoked` and `now_epoch >= expires_at_epoch` enforced in `ShareService.get_public_share`; API Gateway per-route throttling (`10` burst / `5` RPS). Tested in `test_share_service.py` & `test_deletion_and_revocation.py`. | Mitigated & Tested |
| **T-04** | **PII / Coordinate Leakage in Logs or Public Endpoints:** Precise GPS, phones, emails, Bearer JWTs, notes, or raw share paths leaked to logs or public responses. | Information Disclosure | High | `PublicShareResponse` strict allowlist; `StructuredJsonFormatter` + `redact_data`/`redact_text` scrubs sensitive keys and `Bearer`/email/`/share/` patterns in messages and tracebacks; EMF metrics use `Environment` dimension only. Tested in `test_metrics_and_redaction.py`. | Mitigated & Tested |
| **T-05** | **Stale or Duplicate Scheduler Events:** EventBridge delivers duplicate or late check-in/escalation triggers. | Tampering / False Escalation | High | Schedule payload validates `expected_journey_version` & `checkin_id`; conditional DynamoDB transaction requires matching status & version; stale events exit safely and emit `StaleSchedulerEventsIgnored`. Tested in `test_scheduler_processors.py`. | Mitigated & Tested |
| **T-06** | **Duplicate Journey / SOS / SMS Notifications:** Client retries or SQS redelivery duplicates side effects. | Tampering / Repudiation | Medium–High | Required `Idempotency-Key` with canonical SHA-256 `request_hash` check in `IdempotencyRecords`; deterministic `notification_id` conditional write in `NotificationOutbox`; atomic `PENDING -> SENDING` claim. Tested in `test_idempotency_service.py`, `test_sos_handler.py`, and `test_outbox_dispatcher.py`. | Mitigated & Tested |
| **T-07** | **Accidental SOS Activation:** User taps SOS accidentally on mobile screen. | Usability / False Alarm | Medium | Two-step confirmation dialog (`SosConfirmDialog.tsx`) requiring checkbox acknowledgment + `112`/`911` non-dispatch callout; backend requires `confirmed: true`; `Cancel False Alarm` sends `ESCALATION_FALSE_ALARM`. Tested in `SosAndRiskFlow.test.tsx` & `test_sos_service.py`. | Mitigated & Tested |
| **T-08** | **Location Spoofing or Post-Consent Ingestion:** Impossible coordinates, flood updates, or uploads after consent disabled / journey ended. | Tampering / Cost | Medium | Finite/range coordinate validation, bounded timestamp age, active journey & `location_sharing_enabled` checks (`409`), 15s rate limit (`429`), 24h TTL (`JourneyLocations`). Tested in `test_location_service.py`. | Mitigated & Tested |
| **T-09** | **Credential / Secret Exposure or Vulnerable Dependencies:** Static keys, unsafe patterns, or high-severity CVEs. | Elevation of Privilege | Critical | `.gitignore` excludes `.env*`; no AWS IAM keys in frontend bundle; `bandit`, `pip-audit`, `npm audit --audit-level=high`, and `cfn-lint` enforced in `.github/workflows/ci.yml`. | Mitigated & Enforced |
| **T-10** | **Cloud Cost / SMS Spend Exhaustion or Unobserved Failures:** Unbounded Lambda/SQS retries or silent delivery drops. | Denial of Wallet / Availability | High | Stage throttling (`20` burst / `10` RPS), SQS `maxReceiveCount: 3` -> DLQ isolation, `BillingMode: PAY_PER_REQUEST`, CloudWatch dashboard & 6 alarms (`DLQVisible`, `OutboxBacklogAge`, `NotificationsFailed`, `HttpApi5xx`, `DeadlineProcessorErrors`, `DeadlineProcessorLatency`). Tested in `test_failure_injection.py` & `test_sam_template.py`. | Mitigated & Tested |

---

## 3. Non-Goals & Residual Risks (Disclosed in UI & Docs)
- **Browser background GPS / timer suspension:** Mobile OSes suspend background PWA execution; server-side EventBridge schedules enforce check-in deadlines and stale locations are explicitly marked `Stale (>3m old)`.
- **No direct emergency dispatch:** NightShield notifies designated trusted contacts only and does not replace `112` / `911` / local emergency services.
- **At-least-once external delivery:** Provider timeouts can create delivery ambiguity; NightShield uses deterministic outbox IDs and DLQ isolation without claiming impossible exactly-once external SMS delivery.
- **Low-volume / zero-cost alert notifications in dev:** CloudWatch alarms evaluate automatically in AWS without paid SNS SMS charges by default (`EnableRealSms=false`).
- **Frontend dev-only toolchain advisories (`vitest`/`tinypool`):** `npm audit --omit=dev --audit-level=high` reports 0 vulnerabilities in shipped runtime dependencies (`react`, `react-dom`, `react-router-dom`, `@tanstack/react-query`, `amazon-cognito-identity-js`). Remaining `tinypool`/`glob`/`minimatch` advisories affect only build/test `devDependencies` (not included in the compiled PWA bundle).
