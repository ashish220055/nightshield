# NightShield

**NightShield** is a privacy-first personal safety and journey monitoring Progressive Web App (PWA) backed by an event-driven AWS serverless architecture.

Travellers create journeys with check-in intervals, grace periods, and verified trusted contacts, with optional time-limited location sharing and public tracking links. If a check-in is missed, NightShield sends non-alarmist reminders and follows an idempotent escalation workflow.

> **Important Scope Notice:** NightShield notifies user-designated verified contacts only. It does **not** dispatch police/ambulance services and does **not** guarantee continuous background GPS across all mobile browsers.

---

## Current Status: Production-Ready (`v1.0.0` + M11 Contact App Push & SES Email) — Live Web PWA (`https://nightshield.amplify.app`), `nightshield-prod` (`ap-southeast-2`), & EAS Android Builds

- **Live Web PWA:** `https://nightshield.amplify.app` (AWS Amplify Gen 3, HTTPS, SPA fallback)
- **Target AWS Region:** `ap-southeast-2` (Sydney; project single-Region deployment; `nightshield-prod` with `EnablePitr=true`, `LogRetentionDays=30`, `DevMockContactOtp=""`, `NotificationProvider=mock`, `EnableRealSms=false`, `EmailProvider=ses`)
- **Web Frontend Stack (`frontend/`):** React, TypeScript, Vite, React Router, TanStack Query, Cognito / Mock Auth, Responsive PWA
- **Android Mobile Stack (`mobile/`):** React Native, Expo, TypeScript, Expo Router, `expo-secure-store`, `expo-notifications`, `expo-location`, EAS Build
- **Backend Stack:** Python 3.12, AWS Lambda, API Gateway HTTP API (Cognito JWT Authorizer), Amazon Cognito, DynamoDB (`Users` + `EmailIndex`, `TrustedContacts` + `ContactEmailIndex`, `Journeys`, `CheckIns`, `JourneyEvents`, `NotificationOutbox`, `ShareLinks`, `JourneyLocations`, `IdempotencyRecords`, `DeviceTokens`), EventBridge Scheduler, SQS + DLQ, Amazon SES v2 (`EMAIL` OTP & alerts), AWS SNS (`GCM`/`FCM` contact & traveller push; SMS mocked), CloudWatch
- **IaC & CI/CD:** AWS SAM (`infra/template.yaml`), GitHub Actions (`.github/workflows/deploy.yml` via OIDC)

---

## Local Development Setup

### Prerequisites
- Python `3.12`
- Node.js `22+` and `npm`

### 1. Backend Setup & Local Server
```powershell
py -3.12 -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt -r backend\requirements-dev.txt
Copy-Item backend\.env.example backend\.env
```

Run backend lint, typecheck, and tests:
```powershell
cd backend
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .
.\.venv\Scripts\mypy.exe src tests
.\.venv\Scripts\pytest.exe tests -v
```

Start the local backend server (invokes the Lambda health handlers directly on `http://127.0.0.1:8000`):
```powershell
cd backend
.\.venv\Scripts\python.exe -m src.shared.local_dev_server
```

### 2. Frontend Setup & Local Dev Server
```powershell
cd frontend
Copy-Item .env.example .env
npm install
npm run dev
```

Run frontend checks:
```powershell
cd frontend
npm run lint
npm run typecheck
npm run test
npm run build
```

With both servers running, open `http://localhost:5173` — Vite proxies `/api/*` requests to `http://127.0.0.1:8000`. In local mock auth mode, you can sign up, enter `123456` to confirm email, sign in, and view `/account` (`GET /api/v1/me`).

### 3. Android Mobile App (`mobile/`)
See [docs/android_setup.md](docs/android_setup.md) for local Expo Go wireless/USB ADB setup, Firebase FCM `google-services.json`, AWS SNS Platform Application (`SnsFcmPlatformApplicationArn`), and EAS APK build commands.

### 4. End-to-End Local Demo & Measured Benchmark
Run a complete 19-call traveller-to-contact safety lifecycle (`me`, Android device registration, contact OTP, journey + replay, check-in, location consent + `ANDROID` telemetry, temporary share + revocation, overdue push simulation, SOS, and false-alarm cancellation) using mock providers (zero real SMS):
```powershell
.\backend\.venv\Scripts\python.exe scripts\demo_and_benchmark.py --iterations 10
```

### 5. AWS SAM Deployment (Optional — When Ready for Live `ap-southeast-2` Dev / Prod Stack)
Before deploying, configure an AWS Budget alert (e.g. \$5 USD) in the AWS Billing Console and review cost assumptions in [docs/aws_assumptions_and_costs.md](docs/aws_assumptions_and_costs.md). Deploy manually via SAM CLI using profile `nightshield` (`infra/samconfig.toml.example` or `infra/parameters/prod.json`); note that `.github/workflows/deploy.yml` requires an OIDC role (Paid plan / IAM OIDC provider):
```powershell
cd infra
Copy-Item samconfig.toml.example samconfig.toml
sam validate --template-file template.yaml --region ap-southeast-2 --profile nightshield
sam build --template-file template.yaml
sam deploy --config-file samconfig.toml --region ap-southeast-2 --profile nightshield
```
To delete the stack and stop all resources cleanly:
```powershell
sam delete --stack-name nightshield-dev --region ap-southeast-2 --profile nightshield
```

---

## Documentation

| Document | Purpose |
| :--- | :--- |
| [docs/architecture.md](docs/architecture.md) | High-level AWS architecture, domains, state machine overview, security & observability |
| [docs/database_design.md](docs/database_design.md) | DynamoDB tables, keys, GSIs, conditional-write rules, TTL & privacy |
| [docs/api_contract.md](docs/api_contract.md) | Frozen `/api/v1` endpoints, request/response schemas, error envelope, state transition matrix |
| [docs/threat_model.md](docs/threat_model.md) | STRIDE threat model, abuse cases, mitigations, and residual risks |
| [docs/aws_assumptions_and_costs.md](docs/aws_assumptions_and_costs.md) | `ap-southeast-2` assumptions, cost guardrails, and service-quota checklist |
| [docs/implementation.md](docs/implementation.md) | Milestone-by-milestone delivery roadmap (M0–M10) |
| [docs/antigravity_instruction.md](docs/antigravity_instruction.md) | Engineering protocol, reliability, safety, and Git rules |
| [docs/android_setup.md](docs/android_setup.md) | Android Expo Go ADB workflow, Firebase FCM + AWS SNS push config, EAS APK build & verification checklist |
| [docs/deployment_and_verification.md](docs/deployment_and_verification.md) | Unified architecture diagram, AWS SAM + CI/CD deployment guide, measured benchmarks, regression report & limitations |
| [docs/adr/](docs/adr/) | Architecture Decision Records |
