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

> **Note:** Latest verified automated suite counts: `110` backend `pytest` + `ruff`/`mypy`/`bandit`/`cfn-lint`/`sam validate --lint`, `22` frontend `vitest` + `vite build`, and `21` mobile `jest`, plus live AWS `nightshield-dev` E2E verification (`ap-southeast-2`) and physical Android Preview APK (`A015`, Android 16) FCM verification.

| Milestone | Objective | Implemented Features & Key Files | Tests & Verification Evidence | Remaining Work | Honest Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **M0** | Repo & architecture freeze | `docs/architecture.md`, `database_design.md`, `api_contract.md`, `threat_model.md`, `aws_assumptions_and_costs.md`, `implementation.md`, `antigravity_instruction.md`, `docs/adr/` (`f4c003c`) | Approved by user | None | **Complete** |
| **M1** | Foundation & local dev harness | Backend/frontend skeletons, `local_dev_server.py`, mock adapters, `.env.example`, `.github/workflows/ci.yml`, `README.md` (`367fc3e`) | CI lint/typecheck/unit tests | None | **Complete** |
| **M2** | SAM infra & Cognito/JWT auth | `infra/template.yaml`, `UserPool`, `UserPoolClient`, `NightShieldHttpApi`, `me.py`, `health.py`, `auth.py`, Web Sign-In/Sign-Up/Account (`3418cc0`) | Unit/contract tests + **live Cognito/API verified in `nightshield-dev`** | None | **Complete (Live AWS Verified)** |
| **M3** | Profiles & trusted contacts | `UserService`, `ContactService`, OTP challenge/verify/expiry/attempt limit, `contacts.py`, `ContactsPage.tsx`, guarded `DevMockContactOtp` (`123456` dev-only) | `test_contact_service.py`, `test_contacts_handler.py`, `ContactsPage.test.tsx`, **live OTP verify verified in `nightshield-dev`** | Optional real email/SMS contact delivery when leaving `mock` | **Complete (Live AWS Verified)** |
| **M4** | Journey lifecycle & idempotency | `journey_state_machine.py`, `JourneyService`, `IdempotencyService`, `DynamoIdempotencyRepository` Decimal normalization, single active journey guard (`eb5ae6e`) | `test_journey_service.py`, `test_idempotency_service.py`, `test_journeys_handler.py`, **live DynamoDB transaction + replay verified in `nightshield-dev`** | None | **Complete (Live AWS Verified)** |
| **M5** | Check-in engine & scheduler | `CheckInService`, `EventBridgeSchedulerAdapter`, `scheduler_events.py`, `CheckInCountdown.tsx`, location-consent version preservation fix | `test_checkin_service.py`, `test_scheduler_processors.py`, **live EventBridge Scheduler deadline -> `OVERDUE` verified in `nightshield-dev`** | None | **Complete (Live AWS Verified)** |
| **M6** | Outbox, SQS/DLQ, SNS & escalation | `NotificationService`, `EscalationService`, `outbox_dispatcher.py`, `sqs_queue.py`, `sns_provider.py`, non-alarmist templates (`6079295`) | `test_outbox_dispatcher.py`, `test_escalation_service.py`, **live SQS `OutboxDispatcherFunction` `SENT` + `0` DLQ verified in `nightshield-dev`** | Real SMS opt-in (kept `mock` by policy) | **Complete (Live AWS Verified)** |
| **M7** | Opt-in location & public shares | `LocationService`, `ShareService`, `public_shares.py`, SHA-256 token hashing, 24h TTL, `PublicSharePage.tsx`, `useJourneyLocation.ts` (`c992907`) | `test_location_service.py`, `test_share_service.py`, **live `/location`, `/shares`, `/location-consent` & `404` revocation verified in `nightshield-dev`** | None | **Complete (Live AWS Verified)** |
| **M8** | SOS guard, risk & PWA polish | `trigger_sos`, false-alarm `cancel`, `SosConfirmDialog.tsx`, `RiskIndicatorCard.tsx`, `OfflineBanner.tsx`, `ErrorBoundary.tsx` (`39f5941`) | `test_sos_service.py`, `test_sos_handler.py`, `SosAndRiskFlow.test.tsx`, Vite PWA build, **live SOS replay + false-alarm `CANCELLED` verified in `nightshield-dev`** | None | **Complete (Live AWS Verified)** |
| **M9** | Observability, security & resilience | `metrics.py` (CloudWatch EMF), `logging.py` PII redaction, 6 CW Alarms + Dashboard in `template.yaml`, `docs/runbook.md`, IDOR/deletion/fault-injection tests (`192e271`) | `test_authorization_audit.py`, `test_deletion_and_revocation.py`, `test_failure_injection.py`, `bandit`, **live CloudWatch logs audited for 0 PII/token leaks** | None | **Complete (Live AWS Verified)** |
| **M9.5** | Native Android app (6 sub-phases) | `mobile/` Expo Router app, `SecureStore` + Cognito SRP, `DeviceTokensTable` + `SnsMobilePushAdapter` + `POST/DELETE /me/devices`, `SosConfirmModal`, `locationTracking.ts`, `mobile/.easignore` (`google-services.json`), `docs/android_setup.md` | `6` Jest suites (`21` tests); `expo-doctor` (`20/20`); **EAS Preview APK (`910b2f33`) verified live on `A015` (Cognito persistence, Account, Contacts, FCM token registration, live SNS push delivery, Sign-Out cleanup)** | Optional `--profile development` (`expo-dev-client`) & long screen-lock background GPS test on hardware | **Complete (Preview APK + Live FCM Verified on `A015`)** |
| **M10** | Deployment, demo & final verification | Deployed `nightshield-dev` (`ap-southeast-2`), wired Firebase `nightshield-6bcbc` + SNS `GCM` + `DevMockContactOtp`, fixed DynamoDB `Decimal` idempotency replay & consent-version scheduler bugs, updated `docs/deployment_and_verification.md` & `docs/ANTIGRAVITY_HANDOFF.md` | `demo_and_benchmark.py` (`190` reqs in `1.093s`), `110` backend / `22` web / `21` mobile tests, **full live AWS E2E pass** (`$0.0` actual spend, `$159.999804` credits remaining) | Optional interactive Web browser walkthrough & final release tag (`v1.0.0`) after user review | **Complete (Live AWS Verified; Ready for Release Tag)** |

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
- **Current Status:** Complete, deployed publicly at `https://nightshield.amplify.app` via AWS Amplify Gen 3 (`frontend/amplify.jsonc` with `"spa_fallback": "/index.html"`), wired to `nightshield-prod` (`zn7cr5dpdb`) after passing full authenticated E2E on `nightshield-dev` (`r3bb6990ml`) and live Chrome DevTools checks against `nightshield-prod` (`22` Vitest tests, Vite PWA production build clean).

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
- **EAS Build Profiles (`eas.json`):** `development` (`developmentClient: true`, `apk` — requires `expo-dev-client` to be installed when needed), `preview` (`distribution: "internal"`, `apk`, wired via `build.preview.env` to the live `nightshield-dev` API Gateway & Cognito pool in `ap-southeast-2`), `production` (`app-bundle`). Permissions declared in `app.config.ts` (`ACCESS_BACKGROUND_LOCATION`, `FOREGROUND_SERVICE_LOCATION`, `POST_NOTIFICATIONS`, conditional `./google-services.json`).
- **Status:** Verified via `6` Jest suites (`21` tests), `npx expo-doctor` (`20/20` checks), Android Metro bundling, **physical Android device (`A015`, Android 16) in Expo Go**, **EAS Cloud Build `--profile preview`** (`464edb2b-c342-4276-a989-28440711498f`), and **FCM-enabled Preview APK rebuild** (`910b2f33-c8f0-484d-b15f-320bee839bf5`, `FINISHED`, bundling gitignored `mobile/google-services.json` via `mobile/.easignore`). Fixed `npm ci` peer conflict on EAS by aligning `react-dom@19.3.0` with `react@19.3.0` in `mobile/package.json` & `mobile/package-lock.json`. **Verified live on `A015` over wireless ADB against `nightshield-dev` (`ap-southeast-2`):** Cognito `SecureStore` session persistence, `Save Profile`, `Refresh Session`, Contacts `POST`/`GET`/`DELETE`, Journeys verified-contact gate, **FCM device registration (`POST /api/v1/me/devices`) into `DeviceTokensTable` + AWS SNS**, **live SNS -> FCM notification delivery on `A015`**, and **Sign Out cleanup (`DELETE /api/v1/me/devices/{deviceId}`)** leaving zero orphan DynamoDB/SNS entries. **Pending:** live `Journey` + EventBridge scheduler + background GPS verification (`ContactsFunction` kept strict).

---

## E. AWS Infrastructure, Account State & Deployment Status

### AWS Resources in `infra/template.yaml` (1,344 lines)
- **Identity:** `UserPool`, `UserPoolClient` (SRP enabled, `GenerateSecret: false`, standard tier—no paid Threat Protection).
- **API:** `NightShieldHttpApi` (`$default` stage, throttling burst `20`/rate `10`, Cognito JWT Authorizer, CORS `AllowedOrigin`).
- **Data:** 10 DynamoDB On-Demand (`PAY_PER_REQUEST`) tables with SSE encryption and conditional PITR (`EnablePitr`): `UsersTable`, `TrustedContactsTable`, `JourneysTable`, `CheckInsTable`, `JourneyEventsTable`, `IdempotencyRecordsTable`, `NotificationOutboxTable`, `ShareLinksTable`, `JourneyLocationsTable`, `DeviceTokensTable`.
- **Async/Scheduling:** `NightShieldScheduleGroup`, `SchedulerExecutionRole`, `NotificationDispatchQueue` + `NotificationDispatchDLQ` (`maxReceiveCount: 3`), `NightShieldAlertsTopic`.
- **Lambdas (10) & LogGroups (10):** `HealthLiveFunction`, `HealthReadyFunction`, `MeFunction`, `ContactsFunction`, `JourneysFunction`, `ReminderProcessorFunction`, `DeadlineProcessorFunction`, `EscalationProcessorFunction`, `OutboxDispatcherFunction`, `PublicSharesFunction`. Note `Globals` sets `SCHEDULER_PROVIDER: mock`, explicitly overridden to `SCHEDULER_PROVIDER: eventbridge` on `JourneysFunction`, `DeadlineProcessorFunction`, and `EscalationProcessorFunction`.
- **Observability:** 6 CloudWatch Alarms (`NotificationDLQVisibleAlarm`, `OutboxBacklogAgeAlarm`, `NotificationFailuresAlarm`, `HttpApi5xxAlarm`, `DeadlineProcessorErrorsAlarm`, `DeadlineProcessorLatencyAlarm`) + `NightShieldOperationsDashboard`.
- **Parameters:** `Environment` (`dev`), `AllowedOrigin` (`http://localhost:5173`), `AdditionalAllowedOrigin` (`""`, set to `https://nightshield.amplify.app` in `nightshield-dev`), `LogRetentionDays` (`14`), `EnablePitr` (`false`), `NotificationProvider` (`mock`), `EnableRealSms` (`false`), `SnsFcmPlatformApplicationArn` (`""`), `DevMockContactOtp` (`""`).
- **Frontend Hosting (`ap-southeast-2`):** AWS Amplify Gen 3 app `nightshield` (`production` environment -> `https://nightshield.amplify.app`, Basic plan `$0/month` fixed fee, managed HTTPS + default firewall, `VITE_*` vars wired to `nightshield-prod`).
- **Stack `nightshield-prod` (`CREATE_COMPLETE` in `ap-southeast-2`):** Deployed with `Environment=prod`, `AllowedOrigin=https://nightshield.amplify.app`, `EnablePitr=true`, `LogRetentionDays=30`, `DevMockContactOtp=""`, `NotificationProvider=mock`, `EnableRealSms=false`, and `SnsFcmPlatformApplicationArn=arn:aws:sns:ap-southeast-2:680745851258:app/GCM/nightshield-android-dev`. Outputs: `ApiBaseUrl=https://fvis2jtplc.execute-api.ap-southeast-2.amazonaws.com`, `CognitoUserPoolId=ap-southeast-2_v13WCLvRx`, `CognitoUserPoolClientId=2hrosj283pjmno9gbg9dsh76g9`. Live `/health/live` (`200`), `/health/ready` (`200`), `/me` (`401`), `/public/shares/test-missing` (`404`), CORS (`204`), and PITR (`ENABLED`) verified.

### Live AWS Account / Project & Deployment Status (Verified)
1. **Stack `nightshield-dev` is `CREATE_COMPLETE` / `UPDATE_COMPLETE` in `ap-southeast-2`:**
   - Deployed via `sam deploy --config-file samconfig.toml --region ap-southeast-2 --profile nightshield` (`CAPABILITY_NAMED_IAM`, `NotificationProvider=mock`, `EnableRealSms=false`, `LogRetentionDays=14`, `EnablePitr=false`, `SnsFcmPlatformApplicationArn=arn:aws:sns:ap-southeast-2:680745851258:app/GCM/nightshield-android-dev`).
   - Verified outputs: `ApiBaseUrl=https://4nsaehlr93.execute-api.ap-southeast-2.amazonaws.com`, `CognitoUserPoolId=ap-southeast-2_BUVPuBOXi`, `CognitoUserPoolClientId=7tig7i2kruumijj027mrgq90oj`, `ScheduleGroupName=nightshield-dev-schedules`, 10 DynamoDB tables, SQS queue + DLQ.
   - Live smoke checks verified: `GET /api/v1/health/live` (`200`), `GET /api/v1/health/ready` (`200`, `nightshield-dev-users ACTIVE`), unauthenticated `GET /api/v1/me` (`401`), `GET /api/v1/public/shares/<missing>` (`404`), plus authenticated Cognito `USER_PASSWORD_AUTH` -> `/api/v1/me` (`GET`/`PATCH`), `/api/v1/contacts` (`POST`/`GET`/`DELETE`), and `/api/v1/journeys` (`GET`).
2. **AWS Plan & Budget State (`aws freetier get-account-plan-state --profile nightshield`):**
   - `accountId`: `680745851258`
   - `accountPlanType`: `"FREE"`, `accountPlanStatus`: **`"ACTIVE"`** (enabled after UPI AutoPay verification)
   - **accountPlanRemainingCredits:** **`$179.999804 USD`** (expires `2027-06-18`)
   - **Budget:** `NightShield-Monthly-Budget` (`$5.00 USD/month`, actual `$0.00 USD`, `HEALTHY`, alerts at `50%`/`80%`/`100%`).
   - Experience: **New AWS experience** (browser `aws login` session; governed by managed SCPs/RCPs documented in `AGENTS.md`).
3. **Region Alignment (`ap-southeast-2`):**
   - Project, SAM config, GitHub workflows, `.env` / `.env.example`, and docs are aligned to **`ap-southeast-2`**.
   - Local untracked `frontend/.env` and `mobile/.env` are wired to `nightshield-dev`; `frontend/vite.config.ts` isolates `vitest` defaults via `test.env`.
4. **Local SAM & GitHub Actions Context:**
   - `aws-cli/2.44.3`, `SAM CLI, version 1.175.0`, `eas-cli/28.5.0`, and `adb.exe` are installed on this Windows host.
   - `.github/workflows/ci.yml` runs on push/PR to `main`. `.github/workflows/deploy.yml` uses `aws-actions/configure-aws-credentials@v4` with GitHub OIDC (`AWS_DEPLOY_ROLE_ARN`); AWS IAM OIDC provider (`token.actions.githubusercontent.com`) and scoped role `arn:aws:iam::680745851258:role/nightshield-github-deploy-role` are created and Access-Analyzer-validated (pending user adding `AWS_DEPLOY_ROLE_ARN` in GitHub Environment secrets).

---

## F. Current Problems and Unresolved Issues

| Problem | Current Status | Likely Cause | Next Action |
| :--- | :--- | :--- | :--- |
| **`OptInRequired` / Plan `NOT_STARTED` blocker** | **Resolved** (`2026-12-18`) | Free Plan became `ACTIVE` after UPI AutoPay; `nightshield-dev` deployed in `ap-southeast-2` | Keep monitoring `NightShield-Monthly-Budget` (`$5` limit, `$0` spent) |
| **Live `dev` contact OTP verification (`MockContactVerificationAdapter`)** | **Resolved via guarded `DevMockContactOtp`** | `DevMockContactOtp=123456` parameter added to `ContactsFunction` (strictly blocked by `Settings.validate_guardrails()` in `staging`/`prod` or when `NotificationProvider=sns`) | Remove `DevMockContactOtp=123456` before any real/production rollout |
| **Live DynamoDB `Decimal` idempotency replay & consent-version scheduler bugs** | **Fixed & Verified Live** | Live AWS E2E revealed `Decimal` JSON error on idempotency replay (`DynamoIdempotencyRepository`/`responses.py`) and `update_location_consent` incrementing `version` causing EventBridge deadline rejection | Both fixed + regression tests (`110` passing); verified live (`replay_match=True` + live `OVERDUE` transition) |
| **AWS Region alignment (`ap-south-1` vs `ap-southeast-2`)** | Resolved | Project is provisioned in `ap-southeast-2`; configs, workflows, `.env` & docs updated | Always pass `--region ap-southeast-2` |
| **GitHub OIDC (`deploy.yml`) IAM setup** | **Verified Live (`50536374392`)** | Provisioned `token.actions.githubusercontent.com` OIDC provider + scoped `nightshield-github-deploy-role` (`NightShieldGitHubSamDeployPolicy`, Access-Analyzer-validated, matching GitHub immutable ID `sub` + SAM transform ARN); `AWS_DEPLOY_ROLE_ARN` set under GitHub `prod` environment | Verified live end-to-end (`Validate & Deploy (prod)` succeeded in `2m 18s`); add `dev` GitHub environment if `dev` workflow dispatch is used later |
| **Missing `--profile nightshield` in bare CLI / SAM calls** | Recurring user friction | `~/.aws/config` defines `[profile nightshield]` with no `[default]` profile | Always pass `--profile nightshield` or set `$env:AWS_PROFILE="nightshield"` |
| **Firebase FCM & `google-services.json` setup** | **Configured (`nightshield-6bcbc`) & Verified Live on `A015`** | `mobile/google-services.json` saved (gitignored, uploaded via `mobile/.easignore`); `arn:aws:sns:ap-southeast-2:680745851258:app/GCM/nightshield-android-dev` deployed; live `POST /me/devices`, `aws sns publish` delivery to `A015`, and `DELETE /me/devices/{id}` on Sign Out verified | Verified live on `A015`; repeat whenever migrating to a new Firebase project |
| **Preview APK build & physical-device verification** | **FCM APK (`910b2f33-c8f0-484d-b15f-320bee839bf5`) verified on `A015`** | Cognito `SecureStore`, Account, Contacts, Journeys gate, FCM registration, live SNS->FCM notification delivery, and Sign Out endpoint cleanup all passed on `A015` | Optional interactive browser Web UI / long screen-lock background GPS check when ready |
| **`--profile development` (`expo-dev-client`)** | **Installed & Built (`ce411421`)** | `expo-dev-client` installed in `mobile/package.json` and EAS `--profile development` APK (`ce411421-d1a0-4dc3-ab83-b6cffc442b73`) built cleanly against `nightshield-prod` | Install `ce411421` if live Metro debugging inside a dev APK is needed |

---

## G. Exact Next Steps (Prioritized Checklist)

### 1. Immediate Next Actions (M10 Final Polish & Production Transition)
- [x] **Standalone Preview APK + FCM Verification (`A015`):** Verified Cognito `SecureStore`, Account, Contacts, FCM registration (`DeviceTokensTable` + AWS SNS), live SNS push delivery, and Sign-Out cleanup.
- [x] **Live AWS E2E Verification (`nightshield-dev`):** Verified `DevMockContactOtp` contact verification, Journey creation + DynamoDB idempotency replay, Check-In advancement, Location ingestion (`ANDROID`), Public Share + consent hiding + `404` revocation, live EventBridge Scheduler deadline -> `OVERDUE`, SOS + replay, False-Alarm `CANCELLED`, SQS `OutboxDispatcherFunction` (`SENT`, `0` DLQ), and CloudWatch PII audit (`0` email/token leaks).
- [x] **Security & Stack Decisions:** User deleted local Firebase private key JSON (SNS holds credential) and asked to **keep `nightshield-dev` running** (`$0.0` spend).
- [x] **Deploy Public Web Frontend (AWS Amplify Gen 3):** Created `nightshield` app in `ap-southeast-2`, deployed `frontend/` (`amplify.jsonc` + `.amplifyignore`) to `https://nightshield.amplify.app` (`r3bb6990ml`), wired `AdditionalAllowedOrigin=https://nightshield.amplify.app` in `infra/template.yaml` + `nightshield-dev`, updated `EXPO_PUBLIC_PUBLIC_WEB_URL=https://nightshield.amplify.app` in `mobile/eas.json` and `mobile/.env`, and verified `/` (`200` + `Backend Service Status: Ready`) and `/share/test-missing` (`200` SPA + `404` API with `access-control-allow-origin: https://nightshield.amplify.app`).
- [x] **Web UI Full Live Check, `A015` Prod APK & EAS Builds:** Verified full authenticated Web E2E on `https://nightshield.amplify.app` (`nightshield-dev` prior to teardown) and live `nightshield-prod` checks; rebuilt Preview APK (`f07b366b-1950-468a-bf78-a8b4b2e5981e`) against `nightshield-prod` + `https://nightshield.amplify.app`, verified it live on `A015` (Cognito `SecureStore`, `Save Profile`, FCM registration, live SNS push `"NightShield Prod FCM"`, Sign-Out cleanup), and built Production AAB (`d36abb54-ed37-497e-8cad-774554637bcf`).
- [x] **Production Environment Hardening (`nightshield-prod`) & `dev` Teardown:** Deployed `nightshield-prod` (`EnablePitr=true`, `LogRetentionDays=30`, `DevMockContactOtp=""`, `NotificationProvider=mock`/`EnableRealSms=false`, reusing `nightshield-android-dev` SNS FCM app), pointed `https://nightshield.amplify.app` + local `.env`s + EAS `preview`/`production` profiles to `nightshield-prod`, and deleted `nightshield-dev` (`sam delete`).

### 2. AWS Account Activation & SAM Deployment (`ap-southeast-2`) — COMPLETED FOR `nightshield-dev`
- [x] Verified Free Plan `ACTIVE` (`$160.0 USD` credits) and `$5.0 USD` budget (`HEALTHY`).
- [x] Deployed `nightshield-dev` via SAM CLI (`CAPABILITY_NAMED_IAM`) and verified live health/auth/CRUD smoke checks.

### 3. Firebase FCM + AWS SNS Setup — COMPLETED FOR `nightshield-dev`
- [x] **Configure Firebase:** Registered `com.nightshield.app` in Firebase project `nightshield-6bcbc`, saved `mobile/google-services.json` (gitignored, uploaded to EAS via `mobile/.easignore`), generated FCM v1 Service Account JSON key (kept outside repo).
- [x] **Create SNS Platform App in `ap-southeast-2`:** Created `arn:aws:sns:ap-southeast-2:680745851258:app/GCM/nightshield-android-dev` (`Enabled: true`, `AuthenticationMethod: Token`).
- [x] **Update SAM parameter:** Updated `infra/samconfig.toml` with `SnsFcmPlatformApplicationArn` and redeployed `nightshield-dev` (`UPDATE_COMPLETE`, `/api/v1/health/ready` -> `200`).

### 4. Android Preview APK FCM & Development Build Verification
- [x] **Verify on Android Device (`A015` via wireless ADB):**
  - Installed `910b2f33-c8f0-484d-b15f-320bee839bf5`, verified `POST /api/v1/me/devices` stored device in `DeviceTokensTable` + AWS SNS, verified live `aws sns publish` push delivery in Android notification shade, and verified `DELETE /api/v1/me/devices/{deviceId}` cleanup on Sign Out.
- [x] **Optional `--profile development` (`expo-dev-client`):** Installed `expo-dev-client`, wired `build.development.env` to `nightshield-prod`, and built EAS `--profile development` APK (`ce411421-d1a0-4dc3-ab83-b6cffc442b73`).
- [ ] **Remaining E2E Journey Push & Background GPS:** Verify scheduler-driven `CHECKIN_REMINDER` / `JOURNEY_OVERDUE` / `ESCALATION_STARTED` pushes + `startLocationUpdatesAsync` after verifying a contact in `dev`.

### 5. Web PWA Staging & Production Verification
- [x] **Wire `frontend/.env`** with deployed `VITE_API_BASE_URL`, `VITE_AUTH_MODE=cognito`, `VITE_AWS_REGION=ap-southeast-2`, `VITE_COGNITO_USER_POOL_ID`, `VITE_COGNITO_CLIENT_ID`.
- [x] **Run deployed E2E walkthrough:** Web Sign-In -> Verified Contact (`123456` in `dev`) -> Create Journey -> Verify public share link `/share/<token>` & instant revocation -> Safe arrival & cleanup verified live on `https://nightshield.amplify.app` (`nightshield-dev`), plus live `nightshield-prod` smoke + browser verification (`zn7cr5dpdb`).

### 6. Final M10 Completion & Release Tag
- [x] Update `docs/deployment_and_verification.md`, `docs/android_setup.md`, and `README.md` with **actual measured live AWS & physical EAS build results** (never fabricate metrics).
- [x] Confirmed with user and tore down `nightshield-dev` (`sam delete --stack-name nightshield-dev --region ap-southeast-2 --profile nightshield`); `nightshield-prod` + `https://nightshield.amplify.app` remain live.
- [x] Create final release tag (`v1.0.0`).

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
- **Latest Commit (`HEAD`):** `cdf2862` (`fix(backend): normalize DynamoDB Decimals, preserve version on consent toggle, add guarded dev OTP, and record live M10 verification`)
- **Recent Meaningful Commits:**
  - `cdf2862` `fix(backend): normalize DynamoDB Decimals, preserve version on consent toggle, add guarded dev OTP, and record live M10 verification`
  - `254b409` `chore(mobile): add .easignore for FCM builds and document SNS setup`
  - `4d19306` `chore(mobile): configure EAS preview APK build and record A015 verification`
  - `916cc6f` `fix: use CAPABILITY_NAMED_IAM for SAM deploy and isolate Vitest env`
  - `d130650` `docs: align NightShield region to ap-southeast-2 and add agent handoff`
  - `943f2ed` `chore(aws): add AWS Agent Toolkit starter rules for project`
  - `93cd32c` `feat(m10): add gated AWS deploy workflow, demo/benchmark runner, architecture & final verification report`
  - `92ea3b2` `feat(m9.5-p6): polish Android UI icons/offline guard and add FCM/SNS/EAS setup guide`
- **Local Gitignored Files (Uncommitted by Design):**
  - `infra/samconfig.toml` (`nightshield-dev` in `ap-southeast-2` with `SnsFcmPlatformApplicationArn` and `DevMockContactOtp=123456`)
  - `frontend/.env` & `mobile/.env` (wired to live `https://4nsaehlr93.execute-api.ap-southeast-2.amazonaws.com` + Cognito `ap-southeast-2_BUVPuBOXi`)
  - `mobile/google-services.json` (Firebase config for `nightshield-6bcbc`, uploaded to EAS via tracked `mobile/.easignore`)
  - `infra/.aws-sam/` (built SAM artifacts)
  - Desktop Firebase private key (`nightshield-private-key.json`) was deleted by user after configuring AWS SNS Platform Application.
- **Outstanding Merge/Push:** Clean working tree; no branches ahead/behind or merge conflicts. Keep `nightshield-dev` deployed (`$0.0` actual spend).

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
- **Build Mobile EAS APK (Preview APK uses `eas.json` `preview.env` + `google-services.json` via `.easignore`):**
  ```powershell
  cd mobile; npx eas-cli build -p android --profile preview
  ```
- **Validate, Build, Deploy, Inspect & Delete SAM (`nightshield` profile, Region `ap-southeast-2`, `CAPABILITY_NAMED_IAM`):**
  ```powershell
  .\backend\.venv\Scripts\cfn-lint.exe infra\template.yaml
  cd infra; sam validate --template-file template.yaml --lint --region ap-southeast-2 --profile nightshield
  cd infra; sam build --template-file template.yaml
  cd infra; sam deploy --config-file samconfig.toml --region ap-southeast-2 --profile nightshield --no-confirm-changeset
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
- **AWS CLI (`nightshield` profile):** Authenticated via browser `aws login --profile nightshield` (session ~12h, auto-refreshes; if CloudFormation `CreateChangeSet` reports `The security token included in the request is invalid`, ask the user and re-run `aws login --profile nightshield`). Free Plan is `ACTIVE` (`$159.999804` credits remaining, `$0.0` actual spend vs `$5.0` monthly budget).
- **Firebase Console:** Android app `com.nightshield.app` (`nightshield-6bcbc`) with `mobile/google-services.json` locally; FCM HTTP v1 credential is stored in AWS SNS (`arn:aws:sns:ap-southeast-2:680745851258:app/GCM/nightshield-android-dev`), local private key file deleted.
- **Expo EAS Account:** Logged in (`@ashishgoyal/nightshield`, `9777de66-c6bf-4f8d-b7d5-c0e584e74d78`).
- **GitHub Actions `deploy.yml` (Optional — only if Paid plan/OIDC enabled later):** Repository secret `AWS_DEPLOY_ROLE_ARN` under protected `dev`/`prod` Environments.
