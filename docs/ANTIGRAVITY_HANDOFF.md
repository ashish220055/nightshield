# NightShield — Complete Project Handoff Document

> **Purpose:** Source-of-truth engineering handoff for a new Antigravity account/session with zero prior conversation context. Every fact below is verified against the repository files, Git history, local tooling, and read-only AWS CLI checks as of **2026-12-18** (`main` @ `943f2ed`).
>
> **Important Verification Rule:** Code/documentation written for Milestone 10 exists on `main`, **but AWS deployment, GitHub OIDC deployment, and physical EAS Dev Build FCM/background-location tests are NOT completed**. Treat Milestone 10 as **code/docs prepared locally, cloud deployment & live verification still incomplete**.

---

## A. Project Overview

- **What NightShield does:** A privacy-first personal safety and journey monitoring platform combining a **React Web PWA** (`frontend/`) and a **Native Android App** (`mobile/`) backed by a single **AWS serverless backend** (`backend/`, `infra/`).
- **Problem it solves:** Travellers walking or commuting alone (especially late at night) need automated, reliable missed-check-in detection, explicit SOS alerting to trusted contacts, and temporary privacy-preserving share links—without relying on fragile client-side timers or browser background GPS.
- **Target users:**
  - **Travellers** creating monitored journeys with check-in intervals and grace periods.
  - **Verified Trusted Contacts** (friends/family who verified via OTP before receiving notifications).
  - **Temporary Link Viewers** checking read-only status/location snapshots without needing an account.
- **Core features:**
  - Cognito SRP / refresh authentication (plus `MockAuthAdapter` for zero-cost local dev).
  - Trusted contact OTP verification (email/SMS channels; mock provider by default).
  - Single-active-journey guard + full journey state machine (`DRAFT`, `ACTIVE`, `OVERDUE`, `ESCALATING`, `SAFE`, `CANCELLED`, `EXPIRED`) with cross-platform Web ↔ Android sync.
  - Server-side EventBridge Scheduler reminders & deadlines with DynamoDB version/state staleness checks.
  - Outbox pattern (`NotificationOutbox` + SQS + DLQ + SNS) with bounded retries and non-alarmist templates.
  - Two-step SOS confirmation & false-alarm cancellation.
  - Opt-in location tracking (`PWA` + `ANDROID`) with 24h TTL and expiring, immediately revocable share links (`/share/<token>`).
  - Multi-device Android FCM push support via AWS SNS Platform Application (`POST/DELETE /api/v1/me/devices`) + local fallback reminders.
- **Overall architecture:** Dual clients (`frontend/` Web PWA + `mobile/` Expo Android) → Amazon API Gateway HTTP API (`CognitoJwtAuthorizer`) → Python 3.12 Lambda functions → DynamoDB (10 tables) + EventBridge Scheduler → SQS (+ DLQ) → SNS / SNS Mobile Push (`GCM`) → CloudWatch Logs, EMF metrics & 6 alarms.
- **Technology stack:**
  - **Web (`frontend/`):** React 19, TypeScript, Vite 6, `vite-plugin-pwa`, React Router, TanStack Query, `amazon-cognito-identity-js`, Vitest.
  - **Android (`mobile/`):** React Native `0.88.2`, Expo SDK `58`, TypeScript, Expo Router, `expo-secure-store`, `expo-notifications`, `expo-location`, `expo-task-manager`, `amazon-cognito-identity-js`, EAS Build, Jest (`jest-expo`).
  - **Backend (`backend/`):** Python `3.12`, Pydantic, `boto3`, Ruff, Mypy, Bandit, `pytest`.
  - **Infra & CI (`infra/`, `.github/workflows/`):** AWS SAM / CloudFormation (`template.yaml`), `cfn-lint`, GitHub Actions.

---

## B. Original Development Plan and Milestone Status (M0–M10)

> **Note:** Automated suite counts cited below (`105` backend `pytest`, `22` frontend `vitest`, `21` mobile `jest`, `cfn-lint`) were observed passing at commits `92ea3b2` / `93cd32c` prior to subsequent local uncommitted tweaks (`.gitignore`, `backend/.env.example`, `mobile/package.json`, `infra/samconfig.toml`, `infra/.aws-sam`, `AGENTS.md` in `943f2ed`). Re-run all test commands before starting new work.

| Milestone | Objective | Implemented Features & Key Files | Tests & Verification Evidence | Remaining Work | Honest Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **M0** | Repo & architecture freeze | `docs/architecture.md`, `database_design.md`, `api_contract.md`, `threat_model.md`, `aws_assumptions_and_costs.md`, `implementation.md`, `antigravity_instruction.md`, `docs/adr/` (`f4c003c`) | Approved by user | None (unless region docs need `ap-southeast-2` alignment) | **Complete** |
| **M1** | Foundation & local dev harness | Backend/frontend skeletons, `local_dev_server.py`, mock adapters, `.env.example`, `.github/workflows/ci.yml`, `README.md` (`367fc3e`) | CI lint/typecheck/unit tests | None | **Complete** |
| **M2** | SAM infra & Cognito/JWT auth | `infra/template.yaml`, `UserPool`, `UserPoolClient`, `NightShieldHttpApi`, `me.py`, `health.py`, `auth.py`, Web Sign-In/Sign-Up/Account (`3418cc0`) | Unit/contract tests (`test_auth.py`, `test_me_handler.py`, `test_health_handlers.py`, `AuthFlow.test.tsx`); `cfn-lint` | Live Cognito test after AWS deploy | **Implemented & locally tested; live AWS deploy pending** |
| **M3** | Profiles & trusted contacts | `UserService`, `ContactService`, OTP challenge/verify/expiry/attempt limit, `contacts.py`, `ContactsPage.tsx` (`ea10962`) | `test_contact_service.py`, `test_contacts_handler.py`, `ContactsPage.test.tsx` | Live Cognito/SNS OTP check | **Complete (local/unit tested)** |
| **M4** | Journey lifecycle & idempotency | `journey_state_machine.py`, `JourneyService`, `IdempotencyService`, single active journey guard, `JourneysPage.tsx` (`eb5ae6e`) | `test_journey_service.py`, `test_idempotency_service.py`, `test_journeys_handler.py`, `JourneysPage.test.tsx` | Live DynamoDB transaction check | **Complete (local/unit tested)** |
| **M5** | Check-in engine & scheduler | `CheckInService`, `EventBridgeSchedulerAdapter`, `scheduler_events.py`, `CheckInCountdown.tsx`, stale-version guard (`c8d6ce2`, `5a44465`) | `test_checkin_service.py`, `test_scheduler_processors.py`, `test_eventbridge_scheduler.py`, `test_scheduler_handlers.py` | Live EventBridge Scheduler trigger after AWS deploy | **Implemented & locally tested; live AWS schedule pending** |
| **M6** | Outbox, SQS/DLQ, SNS & escalation | `NotificationService`, `EscalationService`, `outbox_dispatcher.py`, `sqs_queue.py`, `sns_provider.py`, non-alarmist templates (`6079295`) | `test_outbox_dispatcher.py`, `test_escalation_service.py`, `test_sns_and_sqs_adapters.py`, `test_outbox_and_escalation_handlers.py` | Real SNS sandbox verification if SMS enabled | **Complete (mock/unit verified)** |
| **M7** | Opt-in location & public shares | `LocationService`, `ShareService`, `public_shares.py`, SHA-256 token hashing, 24h TTL, `PublicSharePage.tsx`, `useJourneyLocation.ts` (`c992907`) | `test_location_service.py`, `test_share_service.py`, `test_shares_and_location_handlers.py`, `PublicSharePage.test.tsx`, `LocationSharing.test.tsx` | None locally | **Complete (local/unit tested)** |
| **M8** | SOS guard, risk & PWA polish | `trigger_sos`, false-alarm `cancel`, `SosConfirmDialog.tsx`, `RiskIndicatorCard.tsx`, `OfflineBanner.tsx`, `ErrorBoundary.tsx` (`39f5941`) | `test_sos_service.py`, `test_sos_handler.py`, `SosAndRiskFlow.test.tsx`, Vite PWA build | None locally | **Complete** |
| **M9** | Observability, security & resilience | `metrics.py` (CloudWatch EMF), `logging.py` PII redaction, 6 CW Alarms + Dashboard in `template.yaml`, `docs/runbook.md`, IDOR/deletion/fault-injection tests (`192e271`) | `test_authorization_audit.py`, `test_deletion_and_revocation.py`, `test_failure_injection.py`, `test_sam_template.py`, `bandit` | Live CloudWatch alarms/logs observation in AWS | **Implemented & locally verified; live CW telemetry pending** |
| **M9.5** | Native Android app (6 sub-phases) | `a067509`..`92ea3b2`: `mobile/` Expo Router app, `SecureStore` + Cognito SRP, journeys/contacts/check-in, `DeviceTokensTable` + `SnsMobilePushAdapter` + `POST/DELETE /me/devices` + `SosConfirmModal` + Expo Go crash guard, `locationTracking.ts` (`expo-task-manager`), `TemporarySharePanel`, `OfflineBanner`, vector-free `TabIcon`, `docs/android_setup.md` | `6` Jest suites (`21` tests); Android Metro export; physical phone (`A015`, Android 16) in **Expo Go** verified Auth, Contacts OTP, Active Journey, Check-In, SOS/False Alarm, Consent, Shares, TabBar icons | **Real EAS Android Dev Build APK**, Firebase `google-services.json`, AWS SNS Platform App (`SnsFcmPlatformApplicationArn`), **physical FCM delivery**, and **OS background foreground-service location** tests | **Partially verified (Expo Go + Jest verified; EAS Dev Build FCM & BG GPS untested on hardware)** |
| **M10** | Deployment, demo & final verification | Code/docs added in `93cd32c`: `.github/workflows/deploy.yml`, `infra/parameters/prod.json`, `scripts/demo_and_benchmark.py`, `docs/deployment_and_verification.md`, `README.md` | `scripts/demo_and_benchmark.py --iterations 10` (`190` reqs in `1.093s`, `p50=1.53ms`, `p95=15.05ms` locally); `sam validate`/`sam build` done locally (`infra/.aws-sam` exists) | **AWS stack NOT deployed** (`OptInRequired` / free plan `NOT_STARTED` + profile/region mismatch); **GitHub OIDC blocked** on Free plan; live AWS E2E verification, EAS Android verification, final release tag pending | **Incomplete (local assets/benchmarks done; AWS cloud deployment blocked/unverified)** |

---

## C. Backend Implementation (`backend/`)

### Folder Structure
- `backend/src/domain/`: `journey_state_machine.py`, `escalation_policy.py`, `notification_templates.py` (pure business rules).
- `backend/src/models/`: Pydantic v2 schemas (`user.py`, `contact.py`, `journey.py`, `checkin.py`, `notification.py`, `share.py`, `location.py`, `device.py`, `idempotency.py`, `health.py`).
- `backend/src/repositories/`: Abstract interfaces (`interfaces.py`), DynamoDB implementations (`dynamo_*.py`), and in-memory test/local implementations (`memory_*.py`) across all 10 tables.
- `backend/src/integrations/`: Interfaces (`interfaces.py`), local mocks (`mocks.py`), `eventbridge_scheduler.py`, `sqs_queue.py`, `sns_provider.py`, `sns_push_adapter.py`.
- `backend/src/services/`: Business orchestration (`user_service.py`, `contact_service.py`, `journey_service.py`, `checkin_service.py`, `escalation_service.py`, `notification_service.py`, `device_service.py`, `location_service.py`, `share_service.py`, `idempotency_service.py`, `health_service.py`).
- `backend/src/handlers/`: AWS Lambda entrypoints (`health.py`, `me.py`, `contacts.py`, `journeys.py`, `scheduler_events.py`, `outbox_dispatcher.py`, `public_shares.py`).
- `backend/src/shared/`: `auth.py`, `clock.py`, `config.py`, `errors.py`, `logging.py`, `metrics.py`, `responses.py`, `validators.py`, `local_dev_server.py`.

### API Endpoints (`/api/v1`)
- **Public:** `GET /api/v1/health/live`, `GET /api/v1/health/ready`, `GET /api/v1/public/shares/{token}`.
- **Identity & Devices (JWT):** `GET /api/v1/me`, `PATCH /api/v1/me`, `POST /api/v1/me/devices`, `DELETE /api/v1/me/devices/{deviceId}`.
- **Contacts (JWT):** `GET /api/v1/contacts`, `POST /api/v1/contacts`, `POST /api/v1/contacts/{id}/verify`, `DELETE /api/v1/contacts/{id}`.
- **Journeys, Check-Ins, SOS, Location & Shares (JWT):**
  - `POST /api/v1/journeys`, `GET /api/v1/journeys`, `GET /api/v1/journeys/{id}`, `POST /api/v1/journeys/{id}/start`, `POST /api/v1/journeys/{id}/check-ins`, `POST /api/v1/journeys/{id}/safe-arrival`, `POST /api/v1/journeys/{id}/cancel`, `POST /api/v1/journeys/{id}/sos`
  - `PATCH /api/v1/journeys/{id}/location-consent`, `POST /api/v1/journeys/{id}/location` (`source`: `"PWA" | "ANDROID"`, defaults `"PWA"`)
  - `POST /api/v1/journeys/{id}/shares`, `GET /api/v1/journeys/{id}/shares`, `DELETE /api/v1/journeys/{id}/shares/{shareId}`
  - `GET /api/v1/journeys/{id}/events`, `GET /api/v1/journeys/{id}/notifications`
- **Local Dev Only (`local_dev_server.py`):** `GET /api/v1/dev/mock-verifications`, `GET /api/v1/dev/mock-notifications`, `GET /api/v1/dev/mock-pushes`, `POST /api/v1/dev/simulate-deadline`, `POST /api/v1/dev/simulate-escalation`.

### Core Mechanisms
- **Auth & Ownership:** `shared/auth.py` reads `claims.sub` from API Gateway's Cognito JWT Authorizer. Local `local.<base64url>` tokens are accepted **only** when `APP_ENV=local` and `ALLOW_LOCAL_AUTH_BYPASS=true` (`config.py` explicitly rejects `ALLOW_LOCAL_AUTH_BYPASS=true` outside `local`, and rejects `ENABLE_REAL_SMS=true` in `local` or with `mock` provider). All user resources enforce `resource.user_id == caller.user_id`.
- **DynamoDB Tables (10):** `Users` (`PK: user_id`), `TrustedContacts` (`PK: user_id, SK: contact_id`), `Journeys` (`PK: journey_id`; GSI `UserJourneysIndex` on `user_id, created_at`), `CheckIns` (`PK: journey_id, SK: checkin_id`), `JourneyEvents` (`PK: journey_id, SK: occurred_at_event_id`), `IdempotencyRecords` (`PK: user_id, SK: idempotency_key`, TTL `expires_at_epoch`), `NotificationOutbox` (`PK: notification_id`; GSI `JourneyNotificationsIndex` on `journey_id, created_at`), `ShareLinks` (`PK: token_hash`; GSI `JourneySharesIndex` on `journey_id, created_at`, TTL `expires_at_epoch`), `JourneyLocations` (`PK: journey_id, SK: recorded_at_seq`, TTL `expires_at_epoch`), `DeviceTokens` (`PK: user_id, SK: device_id`).
- **Journey State Machine & Check-Ins:** `journey_state_machine.py` enforces allowed transitions and terminal states (`SAFE`, `CANCELLED`, `EXPIRED`). Concurrent active journeys are blocked via `Users.active_journey_id` conditional updates. `CheckInService` creates reminder + deadline EventBridge schedules using deterministic names and embeds `(journey_id, checkin_id, expected_journey_version)`; `deadline_handler` ignores stale/already-confirmed events cleanly.
- **SOS & Escalation:** `POST /journeys/{id}/sos` requires `Idempotency-Key` and `confirmed=true`, transitions `ACTIVE|OVERDUE -> ESCALATING`, sets `escalation_level=1`, queues `SOS_ALERT` outbox items to verified contacts, and emits `ESCALATION_STARTED` push. False-alarm `cancel` emits `ESCALATION_FALSE_ALARM`.
- **Outbox & FCM Push:** `NotificationService` writes `NotificationOutbox` items before queuing `NotificationDispatchQueue` (`maxReceiveCount: 3` -> `NotificationDispatchDLQ`). `outbox_dispatcher.py` uses conditional `claim_for_sending` and `ReportBatchItemFailures`. `DeviceService` + `SnsMobilePushAdapter` store `token_fingerprint` + SNS `endpoint_arn` per `(user_id, device_id)` (never returning raw tokens or ARNs), reuse duplicate endpoints via `SetEndpointAttributes`, publish `"GCM"` payloads on reminder/overdue/escalation, and automatically set `enabled=False` on `EndpointDisabled` / `InvalidParameter` / `NotFound`.
- **Location & Shares:** Coordinates are validated (`lat`, `lon`, `accuracy_meters`, timestamp skew), rate-limited (`>= 15s` spacing), gated on `location_sharing_enabled=True` + non-terminal status, and stored with 24h TTL. Share tokens use `secrets.token_urlsafe(32)`, store SHA-256 `token_hash` only, enforce explicit expiry & `revoked` check on consistent reads, and expose an allowlisted `PublicShareData` DTO (no emails/phones/user IDs).
- **Observability & Error Handling:** `responses.py` returns standard JSON `{"error": {"code", "message", "request_id", "details"}}` envelopes without stack traces. `logging.py` strips bearer tokens, emails, coordinates, share URLs, and sensitive keys before stdout JSON logging.
- **Known Backend Limitations:** Email-channel delivery in `SnsNotificationProvider` relies on an SNS topic (`NightShieldAlertsTopic`) / future SES integration rather than per-contact verified SES emails unless configured; `public_shares` relying solely on API Gateway stage throttling lacks per-IP WAF rate rules on Free Tier; real SNS/DynamoDB/EventBridge code paths are verified via unit/contract mocks rather than a live AWS stack.

---

## D. Web (`frontend/`) and Android (`mobile/`) Applications

### Web Application (`frontend/`)
- **Framework:** React 19 + TypeScript + Vite 6 + `vite-plugin-pwa`, React Router, TanStack Query, `amazon-cognito-identity-js`.
- **Pages & Features:** `LandingPage.tsx`, `SignInPage.tsx`, `SignUpPage.tsx`, `AccountPage.tsx`, `ContactsPage.tsx` (OTP verify + demo OTP hint), `JourneysPage.tsx` (active guard, create, history), `JourneyDetailPage.tsx` (timeline, check-ins, `SosConfirmDialog`, `RiskIndicatorCard`, `useJourneyLocation`, share link creation/revocation), `PublicSharePage.tsx` (`/share/:token`), `OfflineBanner.tsx`, `ErrorBoundary.tsx`.
- **Backend Integration:** `apiClient.ts` attaches `Authorization: Bearer <idToken>`, maps `401` expiry via `AuthContext`, uses Vite `/api` proxy locally or `VITE_API_BASE_URL` in production.
- **Current Status:** Complete and verified (`22` Vitest tests, Vite PWA production build clean, `0` npm prod audit high vulns). Pending live AWS Cognito + API Gateway testing once deployed.

### Android Application (`mobile/`)
- **Architecture:** Expo SDK 58 (`mobile/`), Expo Router file-based routes, TanStack Query, pure RN design tokens (`theme/tokens.ts`), `amazon-cognito-identity-js` with `SecureStoreCognitoStorage` (`expo-secure-store` Keystore adapter).
- **Navigation & Screens:**
  - Root `src/app/_layout.tsx` (registers `locationTracking` task at module level, `PushLifecycleBridge`, TanStack Query + NetInfo focus/online sync).
  - Auth stack (`(auth)/_layout.tsx`): `sign-in.tsx`, `sign-up.tsx` (with confirmation code UI + mock `123456` support).
  - Protected tabs (`(tabs)/_layout.tsx`): `OfflineBanner` + pure-RN vector-free `TabIcon` shapes across `index.tsx` (**Active** Hero Dashboard), `journeys.tsx` (Create & History), `contacts.tsx` (OTP Contacts), `account.tsx` (Profile, Session, Push Devices card).
  - Detail modal/stack: `journey/[id].tsx` (Timeline, Notification History, `LocationSharingPanel`, `TemporarySharePanel`, `SosConfirmModal`).
- **SOS, Push & Notifications (`pushNotifications.ts`):**
  - `isExpoGoRuntime()` detects Expo Go via `expo`'s `isRunningInExpoGo()` + `Constants` fallback (`storeClient`/`expo`).
  - Foreground handler + Android channels (`nightshield-alerts`, `check-in-reminders`) + local check-in reminder deduplication (`checkin-reminder-${checkin_id}`).
  - **In Expo Go:** skips `getDevicePushTokenAsync()`, `addPushTokenListener()`, and `POST /api/v1/me/devices` cleanly (preventing the SDK 53+ Expo Go crash), while keeping local reminders, Auth, Active Journey, and SOS operational.
  - **In EAS Android Dev Build:** registers device FCM token (`POST /api/v1/me/devices`), subscribes token rotation listener, deregisters on `signOut` (`DELETE /api/v1/me/devices/{deviceId}`).
- **Location & Background Tracking (`locationTracking.ts`, `useMobileLocationSharing.ts`):**
  - `requestTwoStageLocationPermissions()` requests *"While using the app"* first, then *"Allow all the time"* only when background tracking is chosen.
  - Foreground interval + single-shot sharing works in both Expo Go and EAS builds once permitted.
  - `NIGHTSHIELD_BACKGROUND_LOCATION_TASK` (`startLocationUpdatesAsync` with Android foreground-service notification + `killServiceOnDestroy: true`) runs in EAS builds, rate-limits client uploads (`15s`), and auto-stops immediately on HTTP `401`/`403`/`409`, consent toggle OFF, share expiry, sign-out, or terminal journey transitions. Never calls `hasStartedLocationUpdatesAsync` in Expo Go.
- **EAS Build Profiles (`eas.json`):** `development` (`developmentClient: true`, `apk`), `preview` (`apk`), `production` (`app-bundle`). Permissions declared in `app.config.ts` (`ACCESS_BACKGROUND_LOCATION`, `FOREGROUND_SERVICE_LOCATION`, `POST_NOTIFICATIONS`, conditional `./google-services.json`).
- **Status:** Verified via `6` Jest suites (`21` tests), Android Metro bundling, and **physical Android device (`A015`, Android 16) in Expo Go**. **Physical EAS Dev Build testing for FCM and background GPS service has not been run yet.**

---

## E. AWS Infrastructure, Account State & Deployment Status

### AWS Resources in `infra/template.yaml` (1,344 lines)
- **Identity:** `UserPool`, `UserPoolClient` (SRP enabled, `GenerateSecret: false`, standard tier—no paid Threat Protection).
- **API:** `NightShieldHttpApi` (`$default` stage, throttling burst `20`/rate `10`, Cognito JWT Authorizer, CORS `AllowedOrigin`).
- **Data:** 10 DynamoDB On-Demand (`PAY_PER_REQUEST`) tables with SSE encryption and conditional PITR (`EnablePitr`): `UsersTable`, `TrustedContactsTable`, `JourneysTable`, `CheckInsTable`, `JourneyEventsTable`, `IdempotencyRecordsTable`, `NotificationOutboxTable`, `ShareLinksTable`, `JourneyLocationsTable`, `DeviceTokensTable`.
- **Async/Scheduling:** `NightShieldScheduleGroup`, `SchedulerExecutionRole`, `NotificationDispatchQueue` + `NotificationDispatchDLQ` (`maxReceiveCount: 3`), `NightShieldAlertsTopic`.
- **Lambdas (10) & LogGroups (10):** `HealthLiveFunction`, `HealthReadyFunction`, `MeFunction`, `ContactsFunction`, `JourneysFunction`, `ReminderProcessorFunction`, `DeadlineProcessorFunction`, `EscalationProcessorFunction`, `OutboxDispatcherFunction`, `PublicSharesFunction`. Note `Globals` sets `SCHEDULER_PROVIDER: mock`, explicitly overridden to `SCHEDULER_PROVIDER: eventbridge` on `JourneysFunction`, `DeadlineProcessorFunction`, and `EscalationProcessorFunction`.
- **Observability:** 6 CloudWatch Alarms (`NotificationDLQVisibleAlarm`, `OutboxBacklogAgeAlarm`, `NotificationFailuresAlarm`, `HttpApi5xxAlarm`, `DeadlineProcessorErrorsAlarm`, `DeadlineProcessorLatencyAlarm`) + `NightShieldOperationsDashboard`.
- **Parameters:** `Environment` (`dev`), `AllowedOrigin` (`http://localhost:5173`), `LogRetentionDays` (`14`), `EnablePitr` (`false`), `NotificationProvider` (`mock`), `EnableRealSms` (`false`), `SnsFcmPlatformApplicationArn` (`""`).

### Live AWS Account / Project & Deployment Status (Verified Read-Only)
1. **No CloudFormation stack is deployed.** Live `aws cloudformation list-stacks --profile nightshield` returned:
   `An error occurred (OptInRequired) when calling the ListStacks operation: The AWS Access Key Id needs a subscription for the service` in **both** `ap-south-1` and `ap-southeast-2`.
2. **AWS Plan State (`aws freetier get-account-plan-state --profile nightshield`):**
   - `accountId`: `680745851258`
   - `accountPlanType`: `"FREE"`
   - `accountPlanStatus`: **`"NOT_STARTED"`**
   - `accountPlanRemainingCredits`: `$100.00 USD` (expires `2027-06-18`)
   - Experience: **New AWS experience** (browser `aws login` session; governed by managed SCPs/RCPs documented in `AGENTS.md`).
3. **Region Alignment (`ap-southeast-2`):**
   - The active AWS project (`[profile nightshield]` in `~/.aws/config`, `infra/samconfig.toml`, and `AGENTS.md`) is assigned to **`ap-southeast-2` (Sydney)**.
   - `.github/workflows/deploy.yml`, `infra/samconfig.toml.example`, `backend/.env.example`, `frontend/.env.example`, `README.md`, and docs (`deployment_and_verification.md`, `android_setup.md`, `aws_assumptions_and_costs.md`, `runbook.md`) have now been aligned to **`ap-southeast-2`** (with `backend/.env.example` restored to `APP_ENV=local` so `ALLOW_LOCAL_AUTH_BYPASS=true` passes `Settings.validate_guardrails()`).
4. **Local SAM & GitHub Actions Context:**
   - `aws-cli/2.44.3` and `SAM CLI, version 1.175.0` are installed on this Windows host. `infra/.aws-sam/` exists locally from a `sam build` run.
   - `.github/workflows/ci.yml` runs on push/PR to `main`. `.github/workflows/deploy.yml` uses `aws-actions/configure-aws-credentials@v4` with GitHub OIDC (`AWS_DEPLOY_ROLE_ARN`), which is **not usable without creating an IAM OIDC provider** (blocked by Free plan / avoided because the user will not upgrade to Paid solely for OIDC). Manual `sam deploy --profile nightshield` is the intended path once account subscription/`NOT_STARTED` state is resolved.
   - `install.ps1` (AWS CLI Windows installer script) sits untracked in repo root.

---

## F. Current Problems and Unresolved Issues

| Problem | Current Status | Likely Cause | Next Action |
| :--- | :--- | :--- | :--- |
| **`OptInRequired` / `SubscriptionRequiredException` / Plan `NOT_STARTED` blocks AWS APIs** | Still observed on `list-stacks` and `dynamodb list-tables` (`2026-12-18`) | Project (`680745851258`) shows `accountPlanType: "FREE"`, `accountPlanStatus: "NOT_STARTED"` — AWS service subscription provisioning/billing verification is not yet active even after initial settings click | Check AWS Console / AWS Settings ([settings.aws.com](https://settings.aws.com/)) billing/plan activation status (or payment/phone verification) until `list-stacks --region ap-southeast-2 --profile nightshield` succeeds |
| **AWS Region alignment (`ap-south-1` vs `ap-southeast-2`)** | Resolved in deployment configs & docs; historical M0 architecture note remains | Project is provisioned in `ap-southeast-2`; configs, workflows, `.env.example` & guides updated to `ap-southeast-2` | Use `--region ap-southeast-2` on all `aws`/`sam` commands |
| **GitHub OIDC (`deploy.yml`) unusable without Paid features** | Blocked | Creating IAM OIDC Identity Provider for GitHub Actions appears gated on Paid tier upgrade | Do not upgrade plan solely for OIDC; use manual `sam deploy --profile nightshield --region ap-southeast-2` |
| **Missing `--profile nightshield` in bare CLI / SAM calls** | Recurring user friction | `~/.aws/config` defines `[profile nightshield]` with no `[default]` profile | Always pass `--profile nightshield` to `aws`/`sam` commands, or set `$env:AWS_PROFILE="nightshield"` in PowerShell |
| **IDE terminal stale `PATH`** | Intermittently recurs across open Electron sessions | Antigravity IDE snapshots `PATH` at startup prior to `aws`/`sam` install | Refresh `$env:Path` in PowerShell or invoke full `aws.exe` path / reopen IDE |
| **AWS Console access under new AWS experience** | Managed IAM / Settings split | Billing/team/spend limits live at `settings.aws.com`; actual AWS resources view via AWS Management Console; `FREE` plan limits certain services | Verify Free Tier service availability (`api-gateway`, `cognito-idp`, `dynamodb`, `lambda`, `scheduler`, `sqs`, `sns`, `cloudwatch`) before deploying |
| **Firebase FCM & `google-services.json` unconfigured** | Pending | No Firebase project created yet; `mobile/google-services.json` absent; `SnsFcmPlatformApplicationArn` is `""` | Create Firebase Android app (`com.nightshield.app`), download `mobile/google-services.json`, generate FCM v1 key, create SNS Platform Application in `ap-southeast-2` |
| **EAS Android Dev Build & native tests not yet run** | Pending | Physical testing ran only inside Expo Go (`SDK 58`); remote FCM & `startLocationUpdatesAsync` require an EAS APK | Run `npx eas-cli build -p android --profile development` (or `preview`), install APK via `adb install`, verify real FCM push & background foreground-service GPS on `A015` |
| **Uncommitted local workspace modifications** | Present in working tree | User/local edits to `.gitignore`, `backend/.env.example` (`APP_ENV=dev`), `mobile/package.json` (`react: 19.3.0`), `mobile/package-lock.json`, untracked `install.ps1`, plus gitignored `infra/samconfig.toml` and `infra/.aws-sam/` | Inspect diffs before committing; do not silently revert `mobile/package.json`, `samconfig.toml`, or `.gitignore` |

---

## G. Exact Next Steps (Prioritized Checklist)

### 1. Immediate Next Actions (Before Touching Cloud)
- [ ] **Inspect Git & working tree:** Verify whether `backend/.env.example` (`APP_ENV=dev`), `.gitignore`, `mobile/package.json`, and `install.ps1` should be kept, reverted (`APP_ENV=local` in `.env.example`!), or committed cleanly (ask user first).
- [ ] **Re-run all local test suites** cleanly (`pytest`, `vitest`, `jest`, `cfn-lint`) to establish current baseline after uncommitted changes.
- [ ] **Confirm Region & AWS plan activation with user:** Ask user to complete free-plan onboarding in AWS Settings ([settings.aws.com](https://settings.aws.com/)) so `accountPlanStatus` moves off `NOT_STARTED`, and confirm aligning docs/configs from `ap-south-1` to `ap-southeast-2`.

### 2. AWS Account Activation & SAM Deployment (`ap-southeast-2`)
- [ ] **Verify AWS subscription readiness:**
  - Command: `aws freetier get-account-plan-state --profile nightshield` & `aws cloudformation list-stacks --region ap-southeast-2 --profile nightshield` (must return `StackSummaries: []` instead of `OptInRequired`).
- [ ] **Set AWS Billing Budget / Spend Guardrail:** Create a USD 5 monthly budget alert in AWS Billing Console.
- [ ] **Validate, Build & Deploy SAM Stack:**
  - Files: `infra/template.yaml`, `infra/samconfig.toml`
  - Dependency: Valid `nightshield` AWS login session (valid 12h; re-run `aws login --profile nightshield` if expired) + Free Tier plan active.
  - Commands: `sam validate --template-file infra/template.yaml --region ap-southeast-2`, `sam build --template-file infra/template.yaml`, `sam deploy --config-file infra/samconfig.toml --profile nightshield --region ap-southeast-2`.
  - Verify: `aws cloudformation describe-stacks --stack-name nightshield-dev --region ap-southeast-2 --profile nightshield` shows `CREATE_COMPLETE` and prints `ApiBaseUrl`, `CognitoUserPoolId`, `CognitoUserPoolClientId`, etc.

### 3. Firebase FCM + AWS SNS Setup
- [ ] **Configure Firebase:** Register `com.nightshield.app` in Firebase Console, download `mobile/google-services.json` (gitignored), generate FCM v1 Service Account JSON key.
- [ ] **Create SNS Platform App in `ap-southeast-2`:** Upload FCM v1 key in AWS SNS → Mobile Push (`GCM`), obtain `SnsFcmPlatformApplicationArn`.
- [ ] **Update SAM parameter:** Update `infra/samconfig.toml` with `SnsFcmPlatformApplicationArn=<ARN>` and redeploy stack (`sam deploy --profile nightshield`).
- [ ] **Verify:** Register a test device token or inspect CloudFormation parameter update.

### 4. Android EAS Development Build & Real-Device Verification
- [ ] **Configure `mobile/.env`** with deployed `ApiBaseUrl`, `CognitoUserPoolId`, `CognitoUserPoolClientId`, `EXPO_PUBLIC_AUTH_MODE=cognito`.
- [ ] **Build APK:** In `mobile/`, run `npx eas-cli build -p android --profile development` (or `preview`) once `google-services.json` exists.
- [ ] **Install & Verify on `A015` (via USB/wireless ADB):**
  - `adb install <downloaded>.apk`
  - Verify Cognito SRP sign-up/sign-in/refresh + `SecureStore`.
  - Verify `POST /api/v1/me/devices` stores device in `DeviceTokensTable` and delivers real **FCM remote push** (`CHECKIN_REMINDER` / `JOURNEY_OVERDUE` / `ESCALATION_STARTED`) via SNS when backgrounded/locked.
  - Verify OS **foreground-service background location** (`startLocationUpdatesAsync`) uploads `ANDROID` points to `JourneyLocationsTable`, stops automatically when consent is revoked from Web or journey marks `SAFE`/`CANCELLED`, and verify Web ↔ Android journey state sync against the live AWS API.

### 5. Web PWA Staging & Production Verification
- [ ] **Wire `frontend/.env`** with deployed `VITE_API_BASE_URL`, `VITE_AUTH_MODE=cognito`, `VITE_AWS_REGION=ap-southeast-2`, `VITE_COGNITO_USER_POOL_ID`, `VITE_COGNITO_CLIENT_ID`.
- [ ] **Run deployed E2E walkthrough:** Web Sign-Up/Sign-In → Verified Contact → Create Journey → Verify EventBridge Scheduler reminder/deadline trigger → Verify CloudWatch Logs (zero PII) & Alarms → Verify public share link `/share/<token>` & instant revocation.

### 6. Final M10 Completion & Release Tag
- [ ] Update `docs/deployment_and_verification.md`, `docs/android_setup.md`, `docs/implementation.md`, and `README.md` with **actual measured live AWS & physical EAS build results** (never fabricate metrics).
- [ ] Ask user whether to keep or tear down (`sam delete`) AWS stack to save credits.
- [ ] Get user sign-off, commit clean documentation updates, and create final release tag (e.g., `v1.0.0`).

---

## H. Important Technical Decisions (MUST PRESERVE)

1. **AWS backend is the sole source of truth** for journey state, check-in deadlines, and escalation (`DynamoDB` + `EventBridge Scheduler`). Never implement safety-critical escalation timers inside Android or the browser.
2. **Never depend on Android background GPS or FCM delivery to keep a journey monitored.** If permissions are denied, Expo Go is used, or Android OS kills background execution, server-side check-in escalation continues cleanly and UI stays honest about reduced tracking.
3. **Remote FCM via AWS SNS Platform Application (`GCM`) is preferred** for Android alerts; local `expo-notifications` scheduling (`checkin-reminder-${checkin_id}`) stays as a deduplicated reminder fallback. Skip `getDevicePushTokenAsync` / `addPushTokenListener` / `hasStartedLocationUpdatesAsync` when `isExpoGoRuntime()` is true.
4. **Safety & Cost Defaults:** Keep `NotificationProvider=mock` and `EnableRealSms=false` by default in dev, CI, demos, and staging unless explicitly approved (due to cost and India DLT regulations).
5. **Non-alarmist vs Emergency distinction:** Missed check-ins represent `"unable to reach traveller / missed check-in"`, NOT confirmed emergencies; SOS requires explicit confirmation (`confirmed=true` + UI checkbox) and shows `112`/`911` emergency-services disclaimer. False-alarm cancellation sends clear resolution messaging.
6. **Web ↔ Android Shared Backend:** Both apps call the exact same API Gateway HTTP API, Cognito User Pool, and DynamoDB tables. `SubmitLocationRequest.source` preserves `"PWA"` default while supporting `"ANDROID"`.
7. **Idempotency & Concurrency:** Conditional DynamoDB writes, journey `version` + `checkin_id` checks on scheduler events, `IdempotencyRecords` SHA-256 request hashing, SQS `ReportBatchItemFailures`, and bounded retries to DLQ.
8. **Privacy & Security:** SHA-256 hash OTP codes, share tokens, and FCM fingerprints; raw share tokens displayed only once; allowlisted public DTO; 24h location TTL; PII-redacted structured logs; zero secrets committed.
9. **New AWS Experience Constraints (`AGENTS.md`):** Respect project single-Region rule (`ap-southeast-2`), managed IAM SCP/RCP boundaries, no Lambda@Edge, no StackSets, no cross-Region replication, and follow `AGENTS.md` AWS skill-lookup & `help_level` instructions when building on AWS.
10. **Strict Milestone Workflow:** Propose → Wait for explicit approval → Implement → Run real tests → Report exact outputs → Manual verification instructions → Commit & push on approval.

---

## I. Git and Repository State

- **Current Branch:** `main` (`origin/main` = `https://github.com/ashish220055/nightshield.git`)
- **Latest Commit (`HEAD`):** `943f2ed` (`chore(aws): add AWS Agent Toolkit starter rules for project`)
- **Recent Meaningful Commits:**
  - `943f2ed` `chore(aws): add AWS Agent Toolkit starter rules for project`
  - `93cd32c` `feat(m10): add gated AWS deploy workflow, demo/benchmark runner, architecture & final verification report`
  - `92ea3b2` `feat(m9.5-p6): polish Android UI icons/offline guard and add FCM/SNS/EAS setup guide`
  - `43bc58b` `feat(m9.5-p5): add Android location tracking, two-stage permissions, and temporary share links`
  - `306df2e` `fix(mobile): guard remote FCM setup in Expo Go to prevent addPushTokenListener crash`
  - `47f8735` `feat(m9.5-p4): add multi-device FCM push via SNS, device endpoints, and Android SOS modal`
  - `d46c89b` `feat(m9.5-p3): add Android journeys, check-in countdown, trusted contacts, profile, and Web sync`
  - `e73263d` `feat(m9.5-p2): add Android Cognito/mock auth, SecureStore persistence, and expiry handling`
  - `a067509` `feat(m9.5-p1): update docs for Android+FCM, add location source, and scaffold Expo mobile app`
  - `192e271` `feat(m9): add CloudWatch observability, security audits, failure injection, and runbook`
- **Current Uncommitted Working Tree (`git status --short` before creating handoff docs):**
  - `M .gitignore` (adds `infra/samconfig.toml`)
  - `M backend/.env.example` (changed `APP_ENV=local` to `APP_ENV=dev`; leave untouched until user decides)
  - `M mobile/package.json` & `M mobile/package-lock.json` (`react` adjusted from `^19.3.1` to `19.3.0`; user's local adjustment — preserve!)
  - `?? install.ps1` (AWS CLI v2 installer script downloaded to repo root)
  - Gitignored local artifacts present: `infra/samconfig.toml` (region `ap-southeast-2`), `infra/.aws-sam/` (built SAM output)
- **Outstanding Merge/Push:** No branches ahead/behind or merge conflicts; uncommitted edits listed above must NOT be discarded or overwritten.

---

## J. Verified Developer Environment & Commands (Windows PowerShell)

**Installed Tooling Verified:**
- Python virtualenv: `c:\Users\ashis\Desktop\nightshield\backend\.venv\Scripts\python.exe` (Python `3.12.10`)
- AWS CLI v2: `C:\Users\ashis\AppData\Local\Programs\Amazon\AWSCLIV2\aws.exe` (`aws-cli/2.44.3`)
- AWS SAM CLI: `SAM CLI, version 1.175.0`
- Android Platform Tools: `C:\Users\ashis\AppData\Local\Android\Sdk\platform-tools\adb.exe` (`Version 37.0.3-16887417`)
- `uv`: `uv 0.12.19`

> *Note on Windows PowerShell 5.1 & IDE terminals:* Use `;` instead of `&&`. If `aws` isn't recognized in an IDE terminal, refresh `PATH`: `$env:Path = [Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [Environment]::GetEnvironmentVariable("Path","User")`. Always pass `--profile nightshield` (or set `$env:AWS_PROFILE = "nightshield"`).

- **Start local backend server (`http://127.0.0.1:8000`):**
  ```powershell
  cd backend; .\.venv\Scripts\python.exe -m src.shared.local_dev_server
  ```
- **Start web frontend (`http://localhost:5173`):**
  ```powershell
  cd frontend; npm run dev
  ```
- **Start mobile Expo Metro (`http://localhost:8081`, Expo Go + ADB):**
  ```powershell
  adb reverse tcp:8000 tcp:8000; adb reverse tcp:8081 tcp:8081
  cd mobile; npx expo start -c --localhost --port 8081
  ```
- **Run backend lint, format, typecheck, security scan & tests:**
  ```powershell
  cd backend; .\.venv\Scripts\ruff.exe check . ..\scripts\demo_and_benchmark.py; .\.venv\Scripts\ruff.exe format --check . ..\scripts\demo_and_benchmark.py; .\.venv\Scripts\mypy.exe src tests; .\.venv\Scripts\bandit.exe -r src -ll -q; .\.venv\Scripts\pytest.exe tests -v
  ```
- **Run frontend lint, typecheck, tests & PWA build:**
  ```powershell
  cd frontend; npm run lint; npm run typecheck; npm test -- --run; npm run build
  ```
- **Run mobile lint, typecheck & Jest tests:**
  ```powershell
  cd mobile; npm run lint; npm run typecheck; npm test -- --ci
  ```
- **Run local E2E demo & benchmark:**
  ```powershell
  .\backend\.venv\Scripts\python.exe scripts\demo_and_benchmark.py --iterations 10
  ```
- **Build Mobile EAS APK (requires EAS login & `google-services.json`):**
  ```powershell
  cd mobile; npx eas-cli build -p android --profile development
  ```
- **Validate, Build, Deploy, Inspect & Delete SAM (`nightshield` profile, Region `ap-southeast-2`):**
  ```powershell
  .\backend\.venv\Scripts\cfn-lint.exe infra\template.yaml
  cd infra; sam validate --template-file template.yaml --region ap-southeast-2 --profile nightshield
  cd infra; sam build --template-file template.yaml
  cd infra; sam deploy --config-file samconfig.toml --region ap-southeast-2 --profile nightshield
  aws cloudformation describe-stacks --stack-name nightshield-dev --region ap-southeast-2 --profile nightshield --query "Stacks[0].Outputs" --output table
  cd infra; sam delete --stack-name nightshield-dev --region ap-southeast-2 --profile nightshield
  ```

---

## K. Environment Variables and External Setup (Names & Sources Only)

### Backend (`backend/.env` / SAM Lambda Environment)
- `APP_ENV`: `"local"` (local server) or `"dev"`/`"prod"` (AWS Lambda, from `Environment` SAM param).
- `AWS_REGION`: Project Region (`ap-southeast-2` in active AWS project & `backend/.env.example`; default literal in `config.py` remains `"ap-south-1"` unless overridden).
- `NOTIFICATION_PROVIDER`: `"mock"` (default) or `"sns"`.
- `ENABLE_REAL_SMS`: `"false"` (safety kill-switch default) or `"true"`.
- `ENABLE_DYNAMODB_CHECK`: `"true"` (AWS) / `"false"` (local in-memory).
- `ALLOW_LOCAL_AUTH_BYPASS`: `"true"` (local server only) / `"false"` (AWS Lambda).
- `SCHEDULER_PROVIDER`: `"mock"` (local / non-scheduler Lambdas) / `"eventbridge"` (`Journeys`, `DeadlineProcessor`, `EscalationProcessor`).
- Table / Queue / Topic names injected automatically by `infra/template.yaml`: `USERS_TABLE_NAME`, `TRUSTED_CONTACTS_TABLE_NAME`, `JOURNEYS_TABLE_NAME`, `JOURNEY_EVENTS_TABLE_NAME`, `CHECKINS_TABLE_NAME`, `OUTBOX_TABLE_NAME`, `SHARE_LINKS_TABLE_NAME`, `JOURNEY_LOCATIONS_TABLE_NAME`, `DEVICE_TOKENS_TABLE_NAME`, `IDEMPOTENCY_TABLE_NAME`, `OUTBOX_QUEUE_URL`, `SNS_TOPIC_ARN`.
- Scheduler & Push ARNs: `SCHEDULER_GROUP_NAME`, `SCHEDULER_ROLE_ARN`, `REMINDER_LAMBDA_ARN`, `DEADLINE_LAMBDA_ARN`, `ESCALATION_LAMBDA_ARN`, `SNS_FCM_PLATFORM_APP_ARN` (from AWS SNS Firebase Platform Application setup).
- Cognito IDs (from CloudFormation outputs): `COGNITO_USER_POOL_ID`, `COGNITO_CLIENT_ID`.

### Web Frontend (`frontend/.env`)
- `VITE_API_BASE_URL`: Empty locally (Vite proxy) or CloudFormation `ApiBaseUrl`.
- `VITE_AUTH_MODE`: `"mock"` or `"cognito"`.
- `VITE_AWS_REGION`: Active AWS project Region (`ap-southeast-2` for deployed stack).
- `VITE_COGNITO_USER_POOL_ID`: CloudFormation `CognitoUserPoolId`.
- `VITE_COGNITO_CLIENT_ID`: CloudFormation `CognitoUserPoolClientId`.

### Android Mobile (`mobile/.env` + `mobile/google-services.json`)
- `EXPO_PUBLIC_API_BASE_URL`: `"http://127.0.0.1:8000"` (over `adb reverse`) or CloudFormation `ApiBaseUrl`.
- `EXPO_PUBLIC_PUBLIC_WEB_URL`: Public web URL base for formatting `/share/<token>` links (`http://127.0.0.1:5173` locally).
- `EXPO_PUBLIC_AUTH_MODE`: `"mock"` or `"cognito"`.
- `EXPO_PUBLIC_COGNITO_USER_POOL_ID`: CloudFormation `CognitoUserPoolId`.
- `EXPO_PUBLIC_COGNITO_CLIENT_ID`: CloudFormation `CognitoUserPoolClientId`.
- `mobile/google-services.json`: Downloaded from Firebase Console for Android package `com.nightshield.app` (gitignored).

### External Accounts & Configuration Needed
- **AWS CLI (`nightshield` profile):** Authenticated via browser `aws login --profile nightshield` (session ~12h, renewable 90 days; requires Free Plan `accountPlanStatus` activation in **AWS Settings**).
- **Firebase Console:** Android app `com.nightshield.app` + FCM HTTP v1 Service Account private key JSON (uploaded to AWS SNS, never committed).
- **Expo EAS Account:** `npx eas-cli login` for cloud Android APK builds.
- **GitHub Actions `deploy.yml` (Optional — only if Paid plan/OIDC enabled later):** Repository secret `AWS_DEPLOY_ROLE_ARN` under protected `dev`/`prod` Environments.
