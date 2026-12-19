# NightShield — Production Deployment Guide, Architecture, Benchmarks & Final Verification Report

This document completes **Milestone 10** documentation & benchmark assets for NightShield: unified architecture diagram, reproducible AWS SAM & GitHub Actions deployment guide (`ap-southeast-2`), end-to-end demo/benchmark runner, measured local reliability report, and known scope limitations.

---

## 1. Unified System Architecture

```mermaid
flowchart LR
    TravWeb["Web PWA (React + Vite)"] --> APIGW["Amazon API Gateway HTTP API (/api/v1)"]
    TravMob["Android App (Expo / React Native)"] --> APIGW
    PublicViewer["Public Tracking Link (/share/token)"] --> APIGW
    TravWeb -. Cognito SRP .-> Cognito["Amazon Cognito User Pool"]
    TravMob -. Cognito SRP + SecureStore .-> Cognito

    APIGW --> Lambdas["Python 3.12 API Lambdas (me, contacts, journeys, public-shares, health)"]
    Lambdas --> DDB["DynamoDB Tables (Users, TrustedContacts, Journeys, CheckIns, JourneyEvents, NotificationOutbox, ShareLinks, JourneyLocations, IdempotencyRecords, DeviceTokens)"]
    Lambdas --> EB["EventBridge Scheduler (Reminders, Deadlines, Escalation)"]
    Lambdas --> SQS["SQS NotificationDispatchQueue + DLQ"]
    EB --> SchedLambdas["Scheduler Lambdas (Reminder, Deadline, Escalation)"]
    SchedLambdas --> DDB
    SchedLambdas --> SQS
    SchedLambdas -. SNS GCM Push .-> SNSFCM["AWS SNS Platform App (FCM v1)"]
    SNSFCM -.-> TravMob

    SQS --> OutboxWorker["OutboxDispatcherFunction"]
    OutboxWorker --> DDB
    OutboxWorker --> Provider["SNS SMS / Email or Mock Provider (Default)"]
    Lambdas --> CW["CloudWatch Logs (PII-redacted), EMF Metrics & 6 Alarms"]
    SchedLambdas --> CW
    OutboxWorker --> CW
```

---

## 2. Production-Like AWS Deployment Instructions (`ap-southeast-2`)

### Guardrails First
- Keep `NotificationProvider=mock` and `EnableRealSms=false` for demos and staging verification (emergency SMS kill-switch documented in [docs/runbook.md](runbook.md)).
- Configure an AWS Billing Budget alert (e.g., USD 5/month) in **AWS Settings → Billing** before creating the stack.

### Option A — Deploy via AWS SAM CLI (`--profile nightshield`, Recommended on Free Plan)
1. Install AWS CLI v2 and AWS SAM CLI (`ap-southeast-2`).
2. Copy `infra/samconfig.toml.example` to `infra/samconfig.toml` (gitignored).
3. Validate, build, and deploy:
   ```powershell
   cd infra
   sam validate --template-file template.yaml --region ap-southeast-2 --profile nightshield
   sam build --template-file template.yaml
   sam deploy --config-file samconfig.toml --region ap-southeast-2 --profile nightshield
   ```
   For production-like parameters (`EnablePitr=true`, `LogRetentionDays=30`), deploy with `--parameter-overrides` matching `infra/parameters/prod.json` (and supply `SnsFcmPlatformApplicationArn` once configured per [docs/android_setup.md](android_setup.md)).
4. Wire stack outputs (`ApiBaseUrl`, `CognitoUserPoolId`, `CognitoUserPoolClientId`) into:
   - `frontend/.env` (`VITE_API_BASE_URL`, `VITE_AUTH_MODE=cognito`, `VITE_AWS_REGION=ap-southeast-2`, `VITE_COGNITO_USER_POOL_ID`, `VITE_COGNITO_CLIENT_ID`)
   - `mobile/.env` (`EXPO_PUBLIC_API_BASE_URL`, `EXPO_PUBLIC_AUTH_MODE=cognito`, `EXPO_PUBLIC_COGNITO_USER_POOL_ID`, `EXPO_PUBLIC_COGNITO_CLIENT_ID`, `EXPO_PUBLIC_PUBLIC_WEB_URL`)

### Option B — Gated GitHub Actions Deployment (`.github/workflows/deploy.yml`)
1. Configure a GitHub Actions OIDC IAM role in AWS (`token.actions.githubusercontent.com` + `nightshield-github-deploy-role`, already provisioned in `ap-southeast-2` project `680745851258`) and store `arn:aws:iam::680745851258:role/nightshield-github-deploy-role` in repository secret `AWS_DEPLOY_ROLE_ARN` under protected GitHub Environments (`dev`, `prod`).
2. Trigger **Actions → NightShield Deploy (AWS SAM) → Run workflow** choosing `environment`, `stack_name`, `allowed_origin`, `notification_provider` (`mock` default), `enable_real_sms` (`false` default), and optional `sns_fcm_platform_app_arn`.
3. The workflow validates `cfn-lint`, runs the backend `pytest` suite, builds with `sam build`, deploys with `sam deploy --no-fail-on-empty-changeset`, and prints deployed stack outputs.

### Teardown
```powershell
sam delete --stack-name nightshield-dev --region ap-southeast-2 --profile nightshield
```

---

## 3. Reproducible E2E Demo & Benchmark Execution

Run the automated traveller-to-contact walkthrough across all core workflows (`me`, `devices`, `contacts` OTP, `journeys` create + replay, `check-ins`, `location-consent`, `location` `ANDROID`, `shares` create/read/revoke, `simulate-deadline`, `sos`, false-alarm `cancel`, `devices` deregister) without AWS spend:

```powershell
.\backend\.venv\Scripts\python.exe scripts\demo_and_benchmark.py --iterations 10
```

### Measured Benchmark Output (Local In-Process `LocalApiHandler`, Mock Providers)
Measured directly via `scripts/demo_and_benchmark.py --iterations 10` on `2026-12-17`:
- **Iterations completed:** `10` full E2E lifecycles (`190` HTTP API requests)
- **Total wall time:** `1.093s`
- **Measured per-request latency (in-process HTTP + memory repositories):**
  - `min`: `0.98 ms`
  - `p50`: `1.53 ms`
  - `p95`: `15.05 ms`
  - `max`: `32.25 ms`
- **Outbound real SMS sent:** `0` (`notification_provider: "mock"`, `real_sms_sent: false`)

### Live AWS Deployment & End-to-End Verification (`nightshield-dev`, `ap-southeast-2`)
Verified directly against deployed `nightshield-dev` (`https://4nsaehlr93.execute-api.ap-southeast-2.amazonaws.com`, Cognito `ap-southeast-2_BUVPuBOXi`, AWS Free Plan `ACTIVE`, `$0.00` spent vs `$5.00` monthly budget):
- **Public & Health endpoints:** `/api/v1/health/live` -> `200`, `/api/v1/health/ready` -> `200` (`nightshield-dev-users` `ACTIVE`), unauthenticated `/api/v1/me` -> `401`, missing public share -> `404`.
- **Identity, OTP & Journey Replay:** Verified Cognito `USER_PASSWORD_AUTH`, `/api/v1/me`, contact verification via `DevMockContactOtp` (`VERIFIED`), journey creation + exact `Idempotency-Key` replay (`replay_match=True`), and `check-ins` advancement (`sequence 1 -> 2`).
- **Location Sharing, Consent & Instant Revocation:** Verified `POST /location` (`ANDROID`), `POST /shares` + `GET /api/v1/public/shares/{token}` (`200`, `Access-Control-Allow-Origin: http://localhost:5173`), `PATCH /location-consent` (`enabled=false` immediately omitted `location`), and `DELETE /shares/{shareId}` (public link immediately returned `404`).
- **EventBridge Scheduler -> SQS -> Outbox & CloudWatch PII Audit:** Verified live `EventBridge Scheduler` deadline trigger transitioned `ACTIVE -> OVERDUE`, followed by idempotent `POST /sos` (`ESCALATING`) and `POST /cancel` (`CANCELLED`), SQS `OutboxDispatcherFunction` delivered `SOS_ALERT` & `ESCALATION_FALSE_ALARM` (`SENT`, `0` DLQ messages), and CloudWatch Logs across `journeys`, `outbox-dispatcher`, and `deadline-processor` leaked `0` emails or share tokens.
- **Physical Android Preview APK + Live FCM Push (`A015`, Android 16):** Verified Cognito `SecureStore` persistence across `am force-stop`, `POST /api/v1/me/devices` -> `DeviceTokensTable` + AWS SNS (`arn:aws:sns:ap-southeast-2:680745851258:app/GCM/nightshield-android-dev`), live `aws sns publish` notification delivery into `A015`'s Android tray (`NightShield Live FCM Test`), and Sign-Out `DELETE /api/v1/me/devices/{deviceId}` cleanup (`0` remaining DynamoDB/SNS entries).
- **Public Web PWA Deployment (`AWS Amplify Gen 3`, `ap-southeast-2`):** Deployed `frontend/` (`amplify.jsonc` with `"spa_fallback": "/index.html"`) to `https://nightshield.amplify.app` (initially against `nightshield-dev` `r3bb6990ml`, then redeployed against `nightshield-prod` `zn7cr5dpdb`). Completed a full authenticated browser E2E walkthrough against `nightshield-dev` (Cognito sign-in -> trusted contact OTP `123456` `VERIFIED` -> `ACTIVE` journey -> live `/share/<token>` tab -> `Revoke` -> `404` `Share Link Unavailable` -> `SAFE` arrival -> contact cleanup & sign-out), and verified in Chrome DevTools against `nightshield-prod` that `/` reports `nightshield-api-prod (prod)` `Ready` (`200`) and `/share/test-missing` returns `404` with `access-control-allow-origin: https://nightshield.amplify.app` and zero CORS/JS errors.
- **Production Environment Hardening (`nightshield-prod`, `ap-southeast-2`):** Deployed `nightshield-prod` (`https://fvis2jtplc.execute-api.ap-southeast-2.amazonaws.com`, Cognito `ap-southeast-2_v13WCLvRx`) with `AllowedOrigin=https://nightshield.amplify.app`, `EnablePitr=true` (verified `ENABLED` on `nightshield-prod-users`), `LogRetentionDays=30`, `DevMockContactOtp=""`, `NotificationProvider=mock`, `EnableRealSms=false`, and `SnsFcmPlatformApplicationArn=arn:aws:sns:ap-southeast-2:680745851258:app/GCM/nightshield-android-dev`. Live smoke checks confirmed `/health/live` (`200`), `/health/ready` (`200`), `/me` (`401`), `/public/shares/test-missing` (`404`), and CORS `OPTIONS` (`204`).
- **Mobile EAS Builds (`f07b366b` Preview APK & `d36abb54` Production AAB):** Updated [mobile/eas.json](mobile/eas.json) (`preview` and `production` profiles) to target `nightshield-prod` (`https://fvis2jtplc.execute-api.ap-southeast-2.amazonaws.com`, Cognito `ap-southeast-2_v13WCLvRx`, `EXPO_PUBLIC_PUBLIC_WEB_URL=https://nightshield.amplify.app`), built both `preview` APK (`f07b366b-1950-468a-bf78-a8b4b2e5981e`) and `production` AAB (`d36abb54-ed37-497e-8cad-774554637bcf`) cleanly on EAS (`FINISHED`), and deleted `nightshield-dev` (`sam delete`).
- **GitHub Actions OIDC Deploy (`deploy.yml`, `prod`):** Verified live end-to-end via `workflow_dispatch` (`https://github.com/ashish220055/nightshield/actions/runs/50536374392`, Attempt #4, `2m 18s` — `cfn-lint` + `110` `pytest`s, `aws-actions/configure-aws-credentials@v4` via `nightshield-github-deploy-role`, `sam validate`, `sam build`, `sam deploy` against `nightshield-prod`, and stack outputs all succeeded).
- **Physical Android Preview APK Live Verification (`A015` against `nightshield-prod`):** Installed `f07b366b` onto `A015` over Wireless ADB, verified Cognito `SecureStore` persistence across `am force-stop`, `Save Profile`, automatic FCM registration into `nightshield-prod-device-tokens` + AWS SNS (`6ed3cad9-27eb-3796-a90c-f0aab481fa2b`), live `aws sns publish` notification delivery into `A015`'s tray (`NightShield Prod FCM`), and Sign-Out `DELETE /api/v1/me/devices/{deviceId}` cleanup (`0` remaining `nightshield-prod-device-tokens` rows).
- **M11 Contact App-to-App Push (`PUSH`) & Amazon SES Email (`EMAIL`) (`nightshield-prod` & `nnuzqlmer3`, `ap-southeast-2`):** Verified SES sender `ashishgoyal220055@gmail.com` (`VerificationStatus: SUCCESS`, `VerifiedForSendingStatus: true`, sandbox `200/day`) and submitted Amazon SES production access request (`aws sesv2 put-account-details`, `MailType=TRANSACTIONAL`, `WebsiteURL=https://nightshield.amplify.app`, `ReviewDetails.Status=PENDING`). Added `UsersTable.EmailIndex` + `TrustedContactsTable.ContactEmailIndex`, consent-first `GET/POST /api/v1/contacts/invites/.../accept|decline`, `SesContactVerificationAdapter` + `ChannelRoutingNotificationProvider` (`EMAIL -> SES`, `PUSH -> DeviceService/FCM`, `SMS -> mock`), and `sns:Publish` `app/GCM/*` + `endpoint/GCM/*` permissions on all four push-sending Lambdas (`ReminderProcessorFunction`, `DeadlineProcessorFunction`, `EscalationProcessorFunction`, `OutboxDispatcherFunction`). Live E2E against `nightshield-prod` & Web PWA (`nnuzqlmer3`) verified `POST /contacts` (`EMAIL+PUSH` `201` with `app_push_linked: false`, `PUSH`-only `201` skipping SES, and `422 VALIDATION_ERROR` on unverified SES sandbox emails), `EMAIL` SOS delivery (`SENT`, SES `MessageId` `010801a290443e29-f6ab7a05-c06a-4239-b89d-c0c76c439412-000000`), and full **physical `A015` M11 APK (`fe239e34-ead5-41de-a69d-bf54ba9ea158`) hardware verification** (Cognito sign-in -> FCM registration `...2baab3f0...` -> tapping **Accept Invite** in `A015` Contacts UI -> `VERIFIED` + `app_push_linked: true` -> Traveller SOS -> `OutboxDispatcher` `SENT` `fcm:1-devices` -> **`NightShield Urgent SOS Alert`** verified in `A015` notification tray -> false-alarm cancel push -> Sign Out cleanup, `0` remaining `DeviceTokens`, `[]` Cognito users).

---

## 4. Final Verification & Regression Matrix (Measured Results)

| Suite / Tool | Scope Covered | Latest Measured Result |
| --- | --- | --- |
| Backend `ruff check .` & `ruff format --check .` | All `117` Python source, script & test files | Passed (`0` lint/format issues) |
| Backend `mypy src tests` | Strict typing across `117` files | Passed (`no issues found`) |
| Backend `bandit -r src -ll -q` | Static security analysis | Passed (`exit 0`) |
| Backend `cfn-lint infra/template.yaml` & `sam validate --lint` | SAM/CloudFormation schema, IAM & resources | Passed (`exit 0`) |
| Backend `pytest tests -v` | Unit, contract, SAM, IDOR/security, failure-injection, M11 `PUSH`/SES/GSIs | **116 passed** |
| Local E2E Demo Benchmark (`scripts/demo_and_benchmark.py --iterations 10`) | `190` full-lifecycle HTTP calls (mock providers) | **`1.085s`** (`p50: 1.76 ms`, `p95: 13.49 ms`) |
| Web Frontend `eslint .` & `tsc -b --noEmit` | React TypeScript strict checks | Passed |
| Web Frontend `vitest run` | Auth, landing, contacts/invites, journeys, SOS, share links | **11 files, 22 tests passed** |
| Web Frontend `vite build` | Production PWA bundle (`vite-plugin-pwa`) | Built `178` modules (`6` precache entries) |
| Mobile Android `eslint .` & `tsc --noEmit` | Expo / React Native TypeScript & hooks purity | Passed (`0` errors, `0` warnings) |
| Mobile Android `jest` | API client, Auth, Journeys, Check-In, Contacts/Invites, SOS/FCM, Location/Shares | **6 suites, 21 tests passed** |
| EAS Android Cloud Builds (`preview` APK + `production` AAB + `development` APK) | M11 `preview` APK (`fe239e34`) + M10 `f07b366b`, `d36abb54`, `ce411421` (`nightshield-prod` + `https://nightshield.amplify.app`) | **`FINISHED`** (`ap-southeast-2` + FCM bundled) |
| Physical Android (`A015`, Android 16, M11 EAS Preview APK `fe239e34`) | Cognito `SecureStore`, FCM Registration, Incoming Invite **Accept Invite**, Live Contact SOS FCM Push (`NightShield Urgent SOS Alert`), Cancel Push & Sign-Out Cleanup | Passed live against **`nightshield-prod`** (`fe239e34`, `f07b366b`) and `nightshield-dev` (`910b2f33`) |

---

## 5. Known Scope Limitations
1. **No emergency services dispatch:** NightShield notifies user-verified trusted contacts only and never dispatches police, fire, or ambulance services. Users must contact local emergency numbers (`112`, `911`, etc.) directly.
2. **SES Production Review Pending & Mock Outbound SMS (`prod` stack):** `EmailProvider=ses` (`SesFromAddress=ashishgoyal220055@gmail.com`) is active in `nightshield-prod`, and Amazon SES production access in `ap-southeast-2` is currently `PENDING` AWS Trust & Safety review (sandbox `200/day` limit until approved), while `NotificationProvider=mock` and `EnableRealSms=false` keep SMS disabled (`SMS` blocked by Free Plan SCP `p-9uja2uwe` + India DLT compliance). Contact **App Push (`PUSH`)** + in-app invite acceptance works for any signed-in NightShield user regardless of SES Sandbox status.
3. **Hardware Screen-Lock Background GPS:** Physical Android verification on `A015` verified Cognito persistence, Account, FCM token registration, live Contact Invite Accept + live SNS/FCM Contact SOS Push delivery (`fe239e34`), and Sign-Out cleanup against `nightshield-prod`. Long-duration screen-lock background GPS (`startLocationUpdatesAsync`) during a multi-minute active journey remains optional to benchmark on hardware; `nightshield-dev` was deleted via `sam delete`.
