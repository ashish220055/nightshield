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
*(Note: Requires Paid plan / IAM OIDC Identity Provider for `AWS_DEPLOY_ROLE_ARN`; use Option A if staying on Free Tier.)*
1. Configure a GitHub Actions OIDC IAM role in AWS and store its ARN in repository secret `AWS_DEPLOY_ROLE_ARN` under protected GitHub Environments (`dev`, `prod`).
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

*(Note: Live AWS Lambda + API Gateway + DynamoDB network/cold-start latencies are not measured above because AWS CLI deployment was not executed against a live AWS account in this workspace.)*

---

## 4. Final Verification & Regression Matrix (Measured Results)

| Suite / Tool | Scope Covered | Latest Measured Result |
| --- | --- | --- |
| Backend `ruff check .` & `ruff format --check .` | All `115` Python source & test files | Passed (`0` lint/format issues) |
| Backend `mypy src tests` | Strict typing across `115` files | Passed (`no issues found`) |
| Backend `bandit -r src -ll -q` | Static security analysis | Passed (`exit 0`) |
| Backend `cfn-lint infra/template.yaml` | SAM/CloudFormation schema, IAM & resources | Passed (`exit 0`) |
| Backend `pytest tests -v` | Unit, contract, SAM, IDOR/security, failure-injection, multi-device FCM | **105 passed** |
| Web Frontend `eslint .` & `tsc -b --noEmit` | React TypeScript strict checks | Passed |
| Web Frontend `vitest run` | Auth, landing, contacts, journeys, SOS, share links | **11 files, 22 tests passed** |
| Web Frontend `vite build` & `npm audit` | Production PWA bundle + prod deps security | Built `178` modules (`2.69s`), `0` high vulns |
| Mobile Android `eslint .` & `tsc --noEmit` | Expo / React Native TypeScript & hooks purity | Passed (`0` errors, `0` warnings) |
| Mobile Android `jest` | API client, Auth, Journeys, Check-In, SOS/FCM, Location/Shares, OfflineBanner | **6 suites, 21 tests passed** |
| Physical Android Device (`A015`, Android 16, Expo Go) | Wireless ADB verification of Auth, Contacts OTP, Check-In, SOS/False Alarm, Consent, Shares, TabBar Icons | Passed with `0` `ReactNativeJS:E` / `AndroidRuntime:E` crashes |

---

## 5. Known Scope Limitations
1. **No emergency services dispatch:** NightShield notifies user-verified trusted contacts only and never dispatches police, fire, or ambulance services. Users must contact local emergency numbers (`112`, `911`, etc.) directly.
2. **Real SMS / Email & Live AWS Deploy:** Notification delivery defaults to `mock`; live Cognito/DynamoDB/EventBridge/SNS behavior is verified against local contracts and `cfn-lint` rather than an active AWS account until `sam deploy` / `deploy.yml` is run.
3. **Android Expo Go vs. EAS Dev Build:** Physical-device verification ran inside Expo Go (`SDK 58`). True remote FCM push delivery and OS background foreground-service location (`startLocationUpdatesAsync`) are verified via unit tests and still require building & installing an EAS development APK with `google-services.json` and `SnsFcmPlatformApplicationArn`.
