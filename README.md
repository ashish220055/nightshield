# NightShield

**Privacy-First Personal Safety & Journey Monitoring Platform** — Serverless on AWS (`ap-southeast-2`), Live Web PWA, and Native Android App.

- **Live Web PWA:** https://nightshield.amplify.app
- **Latest Release:** `v1.1.0` (Contact App-to-App Push via FCM + Amazon SES Email + Live `A015` Hardware & AWS Verified)
- **Target AWS Region:** `ap-southeast-2` (Sydney; single-Region serverless deployment)

> **Scope Notice:** NightShield notifies user-designated, explicitly verified trusted contacts only. It does **not** dispatch police, fire, or ambulance services directly, and continuous background GPS is opt-in per journey (native Android via foreground service / optional on mobile browsers).

---

## Why NightShield?

Solo commuters, students, night-shift workers, and late-night travelers usually face two flawed choices:
1. **Manual texting** (*"Text me when you get home"*), which fails silently if the traveler cannot reach their phone.
2. **Always-on tracking apps**, which drain battery and broadcast constant location history even when nothing is wrong.

**NightShield** takes a privacy-first, event-driven approach:
- Travelers create timed journeys with **check-in intervals**, **grace periods**, and **verified trusted contacts**.
- Location sharing is **disabled by default**; when opted in, coordinates auto-expire in **24 hours** (DynamoDB TTL), and public tracking links use **SHA-256 hashed tokens** that can be **revoked instantly (`404`)**.
- If a check-in is missed or an explicit confirmation-guarded **SOS** is triggered, NightShield escalates cleanly and notifies contacts via **Android App Push (`PUSH` via SNS/FCM)** and/or **Email (`EMAIL` via Amazon SES)**—using non-alarmist wording for missed check-ins and supporting one-tap **False Alarm** cancellation.

---

## Key Features

- **Consent-First Trusted Contacts (`PUSH` + `EMAIL`):**
  - Anti-enumeration `POST /api/v1/contacts` keeps account existence private until accepted.
  - Contacts can verify with a **6-digit Amazon SES OTP** or sign into NightShield and accept/decline their **Incoming Contact Invite** (`GET/POST /api/v1/contacts/invites/.../accept|decline`), linking their Cognito identity (`app_push_linked: true`) for real-time app-to-app push alerts.
- **Idempotent Journey & Check-In State Machine:**
  - `DRAFT` -> `ACTIVE` -> `COMPLETED` / `CANCELLED`, or `ACTIVE` -> `OVERDUE` -> `ESCALATING` -> `CANCELLED` / `COMPLETED`.
  - Protected by `Idempotency-Key` replay records and DynamoDB optimistic locking (`version` attribute).
- **Exact-Time Scheduling & Partial-Batch Alert Outbox:**
  - **AWS EventBridge Scheduler** fires one-shot reminder, deadline, and multi-level escalation events (ignoring stale schedules via journey `version`).
  - **DynamoDB NotificationOutbox + Amazon SQS + DLQ** isolates per-channel delivery (`EMAIL` via Amazon SES v2, `PUSH` via AWS SNS/FCM, `SMS` safely disabled/mocked when gated by DLT/Free Plan).
- **Cross-Platform Clients:**
  - **Web PWA (`frontend/`):** React 19, TypeScript, Vite, React Router, TanStack Query, `vite-plugin-pwa`, offline banner, hosted on **AWS Amplify Gen 3**.
  - **Android App (`mobile/`):** React Native, Expo Router, TypeScript, `expo-secure-store` (Cognito session persistence), `expo-notifications` (Firebase FCM), `expo-location` (opt-in foreground/background GPS), EAS Build.

---

## System Architecture

```mermaid
flowchart TB
    subgraph Clients["Client Applications"]
        Web["React Web PWA<br/>(AWS Amplify Gen 3)<br/>https://nightshield.amplify.app"]
        Android["Android App (Expo / RN)<br/>Cognito SecureStore + FCM + GPS"]
        PublicView["Trusted Contact Browser<br/>(/share/&lt;token&gt; Read-Only View)"]
    end

    subgraph Edge["API & Identity Layer (ap-southeast-2)"]
        APIGW["Amazon API Gateway<br/>HTTP API v2 + CORS"]
        Cognito["Amazon Cognito<br/>User Pool + Native JWT Authorizer"]
    end

    subgraph Compute["AWS Lambda Handlers (Python 3.12)"]
        ApiLambdas["API Lambdas:<br/>Health, Me/Devices, Contacts/Invites,<br/>Journeys/SOS, PublicShares"]
        SchedLambdas["Scheduler Lambdas:<br/>ReminderProcessor,<br/>DeadlineProcessor, EscalationProcessor"]
        OutboxLambda["OutboxDispatcher Lambda<br/>(SQS Partial-Batch Consumer)"]
    end

    subgraph Data["Persistence & Async Queuing"]
        DDB[("Amazon DynamoDB (10 Tables)<br/>GSIs + PITR + 24h TTL + Idempotency")]
        Scheduler["AWS EventBridge Scheduler<br/>One-Shot Check-In & Escalation Timers"]
        SQS["Amazon SQS Queue<br/>+ Dead-Letter Queue (maxReceive=3)"]
    end

    subgraph Delivery["Alert Delivery & Observability"]
        SES["Amazon SES v2<br/>OTP & SOS/Alert Emails (EMAIL)"]
        SNS["Amazon SNS (GCM / FCM)<br/>Traveller Reminders & Contact SOS Push (PUSH)"]
        CW["Amazon CloudWatch<br/>PII-Redacted JSON Logs, EMF Metrics,<br/>6 Alarms & Operations Dashboard"]
    end

    Web -->|HTTPS + JWT| APIGW
    Android -->|HTTPS + JWT| APIGW
    PublicView -->|HTTPS Public Token| APIGW
    APIGW --> Cognito
    APIGW --> ApiLambdas

    ApiLambdas <--> DDB
    ApiLambdas --> Scheduler
    ApiLambdas --> SQS
    ApiLambdas -->|Register Device| SNS

    Scheduler -->|Timed Events| SchedLambdas
    SchedLambdas <--> DDB
    SchedLambdas --> SQS
    SchedLambdas -->|Traveller Push| SNS

    SQS -->|BatchSize 10| OutboxLambda
    OutboxLambda <--> DDB
    OutboxLambda -->|EMAIL| SES
    OutboxLambda -->|PUSH| SNS

    SES -->|Verified OTP & Alerts| PublicView
    SNS -->|FCM Push Tray Alerts| Android

    ApiLambdas -.-> CW
    SchedLambdas -.-> CW
    OutboxLambda -.-> CW
```

### Journey Lifecycle State Machine

```mermaid
stateDiagram-v2
    [*] --> DRAFT: Create Journey
    DRAFT --> ACTIVE: Start Journey
    [*] --> ACTIVE: Create + start_immediately=true
    ACTIVE --> ACTIVE: Confirm Check-In ("I'm Okay")
    ACTIVE --> OVERDUE: Grace Period Expires (EventBridge)
    OVERDUE --> ACTIVE: Late Check-In Recovery
    OVERDUE --> ESCALATING: Escalation Triggered
    ACTIVE --> ESCALATING: Guarded SOS Triggered
    OVERDUE --> ESCALATING: Guarded SOS Triggered
    ESCALATING --> CANCELLED: False Alarm / Cancel (Notifies Contacts)
    ACTIVE --> COMPLETED: Mark Arrived Safely
    OVERDUE --> COMPLETED: Mark Arrived Safely
    ESCALATING --> COMPLETED: Mark Arrived Safely
    ACTIVE --> CANCELLED: Cancel Journey
```

---

## Tech Stack & AWS Services

### AWS Services Used (`ap-southeast-2`)
| Service | Role in NightShield |
| :--- | :--- |
| **AWS Amplify Gen 3** | HTTPS hosting, SPA fallback (`amplify.jsonc`), and fast CI builds for the React Web PWA |
| **Amazon API Gateway (HTTP API v2)** | REST routing, strict CORS, and native **Cognito JWT Authorizer** validation |
| **Amazon Cognito** | User pools, email verification, SRP login, and JWT issuance shared across Web and Android |
| **AWS Lambda (10 functions)** | Python 3.12 handlers for APIs, scheduled processors, and SQS outbox dispatch |
| **Amazon DynamoDB (10 tables)** | `Users` (`EmailIndex`), `TrustedContacts` (`ContactEmailIndex`), `Journeys` (`UserJourneysIndex`), `CheckIns`, `JourneyEvents`, `NotificationOutbox` (`JourneyNotificationsIndex`), `ShareLinks` (`TokenHashIndex`, `JourneySharesIndex`), `JourneyLocations` (`24h` TTL), `DeviceTokens`, `IdempotencyRecords` (`EnablePitr=true`) |
| **AWS EventBridge Scheduler** | Exact one-shot check-in reminder, deadline, and escalation step timers |
| **Amazon SQS + DLQ** | Decoupled notification dispatch (`ReportBatchItemFailures` + 3-retry DLQ) |
| **Amazon SES v2** | Transactional 6-digit contact verification OTPs and SOS/escalation alert emails |
| **Amazon SNS (`GCM`/`FCM`)** | Multi-device Android FCM registration and push alerts for travelers and linked contacts |
| **Amazon CloudWatch** | PII-redacted structured JSON logs (`30d` retention), EMF custom metrics, 6 alarms, dashboard |
| **AWS IAM & OIDC** | Least-privilege per-Lambda execution roles + keyless GitHub Actions OIDC deploy role |
| **AWS CloudFormation** | Deterministic provisioning and parameterized stack updates (`nightshield-prod`) |

### AWS Open-Source & App Stack
- **AWS Open-Source Tools:** **AWS SAM** (`infra/template.yaml`) & **AWS SAM CLI** (`sam validate --lint`, `sam build`, `sam deploy`), **`cfn-lint`**, **`boto3` / `botocore`**, **`amazon-cognito-identity-js`**, **AWS CLI v2**, and **`aws-actions/configure-aws-credentials`** (OIDC).
- **Backend:** Python `3.12`, Pydantic v2, `pydantic-settings`, `ruff`, `mypy` (strict), `bandit`, `pytest`.
- **Web PWA:** React `19`, TypeScript, Vite `6`, React Router `7`, TanStack Query `5`, `vite-plugin-pwa`, Vitest, ESLint.
- **Android Mobile:** React Native, Expo Router, TypeScript, `expo-secure-store`, `expo-notifications`, `expo-location`, Jest, EAS Build.

---

## Repository Structure

```text
nightshield/
├── backend/                  # Python 3.12 Lambdas, domain rules, repositories, services, tests
│   ├── src/
│   │   ├── domain/           # Pure state machine, escalation policy, notification templates
│   │   ├── handlers/         # API Gateway, EventBridge Scheduler, and SQS Lambda entrypoints
│   │   ├── integrations/     # SES v2, SNS FCM push, EventBridge Scheduler, SQS, local mocks
│   │   ├── models/           # Pydantic v2 contracts and DynamoDB schemas
│   │   ├── repositories/     # Abstract interfaces + DynamoDB and in-memory implementations
│   │   ├── services/         # Business orchestration (contacts/invites, journeys, SOS, devices)
│   │   └── shared/           # Auth, config guardrails, clock, PII-redacted logging, local server
│   └── tests/                # Unit, contract, SAM template, security/IDOR, failure-injection tests
├── frontend/                 # React + TypeScript + Vite PWA (hosted on AWS Amplify Gen 3)
├── mobile/                   # Expo Router Android app (FCM push, SecureStore, background GPS)
├── infra/                    # AWS SAM template (template.yaml) & prod parameters
├── scripts/                  # Local E2E lifecycle demo & latency benchmark runner
├── docs/                     # Architecture, DB schema, API contract, STRIDE threat model, runbook
└── .github/workflows/        # CI quality gates (ci.yml) & manual OIDC SAM deploy (deploy.yml)
```

---

## Local Development & Testing

### 1. Backend (`backend/`)
```powershell
py -3.12 -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt -r backend\requirements-dev.txt
Copy-Item backend\.env.example backend\.env

cd backend
.\.venv\Scripts\python.exe -m ruff format --check src tests
.\.venv\Scripts\python.exe -m ruff check src tests
.\.venv\Scripts\python.exe -m mypy src tests
.\.venv\Scripts\python.exe -m bandit -r src -ll -q
.\.venv\Scripts\python.exe -m pytest tests -v
```
Start the local backend dev server (`http://127.0.0.1:8000`):
```powershell
cd backend
.\.venv\Scripts\python.exe -m src.shared.local_dev_server
```

### 2. Web PWA (`frontend/`)
```powershell
cd frontend
Copy-Item .env.example .env
npm install
npm run lint
npm run typecheck
npm test -- --run
npm run build
npm run dev
```
Open `http://localhost:5173` (Vite proxies `/api/*` to `http://127.0.0.1:8000`; in local mock auth mode, confirm sign-up with OTP `123456`).

### 3. Android Mobile App (`mobile/`)
```powershell
cd mobile
Copy-Item .env.example .env
npm install
npm run lint
npm run typecheck
npm test -- --ci
```
See [docs/android_setup.md](docs/android_setup.md) for USB/Wireless ADB testing, Firebase `google-services.json`, AWS SNS FCM Platform Application setup, and EAS builds.

### 4. Local End-to-End Demo & Benchmark
Run a 19-call full safety lifecycle (device registration, contact OTP, journey + replay, check-in, opt-in location, share + revocation, overdue simulation, SOS, and false-alarm cancellation) using local mocks:
```powershell
.\backend\.venv\Scripts\python.exe scripts\demo_and_benchmark.py --iterations 10
```

---

## AWS Deployment

### Production Backend (`infra/template.yaml` via AWS SAM)
Before deploying, configure a monthly AWS Budget alert (see [docs/aws_assumptions_and_costs.md](docs/aws_assumptions_and_costs.md)) and never commit `infra/samconfig.toml`, `.env` files, or `mobile/google-services.json`.

```powershell
cd infra
Copy-Item samconfig.toml.example samconfig.toml
sam validate --lint --template-file template.yaml --region ap-southeast-2 --profile nightshield
sam build --template-file template.yaml
sam deploy --config-file samconfig.toml --config-env prod --region ap-southeast-2 --profile nightshield
```
Or trigger a manual `workflow_dispatch` deployment via [.github/workflows/deploy.yml](.github/workflows/deploy.yml) using GitHub OIDC (`AWS_DEPLOY_ROLE_ARN`).

### Web PWA (`frontend/` via AWS Amplify Gen 3)
```powershell
cd frontend
aws amplifygen3 deploy -e production --region ap-southeast-2 --profile nightshield --logs
```

---

## Verification Matrix (Measured Results)

| Check / Environment | Result |
| :--- | :--- |
| Backend (`ruff`, `mypy`, `bandit`, `cfn-lint`, `pytest`) | **116 passed** (`0` lint/type/security issues) |
| Web PWA (`eslint`, `tsc`, `vitest`, `vite build`) | **11 files, 22 tests passed** (`178` modules built) |
| Android Mobile (`eslint`, `tsc`, `jest`) | **6 suites, 21 tests passed** |
| Local E2E Benchmark (`190` HTTP lifecycle requests) | **`1.085s`** (`p50: 1.76 ms`, `p95: 13.49 ms`) |
| Live `nightshield-prod` + Web PWA (`ap-southeast-2`) | Verified `/health/*`, Cognito auth, `EMAIL` OTP & SOS delivery via Amazon SES, invite `accept`/`decline`, `PUSH` outbox, PITR (`ENABLED`), and cleanup |
| Physical Android (`A015`, EAS Preview APK `fe239e34`) | Verified `SecureStore` persistence, live FCM registration, tapping **Accept Invite**, live **`NightShield Urgent SOS Alert`** tray notification (`fcm:1-devices`), false-alarm cancel push, and Sign-Out cleanup |

---

## Documentation

| Document | Purpose |
| :--- | :--- |
| [docs/architecture.md](docs/architecture.md) | AWS serverless architecture, domains, state machine, security & observability |
| [docs/database_design.md](docs/database_design.md) | DynamoDB tables, keys, GSIs, conditional writes, TTL & privacy |
| [docs/api_contract.md](docs/api_contract.md) | `/api/v1` endpoints, request/response schemas, error envelopes |
| [docs/threat_model.md](docs/threat_model.md) | STRIDE threat model, mitigations, and residual risks |
| [docs/aws_assumptions_and_costs.md](docs/aws_assumptions_and_costs.md) | `ap-southeast-2` assumptions, cost guardrails, and service limits |
| [docs/android_setup.md](docs/android_setup.md) | Android ADB workflow, FCM + SNS push config, and EAS build verification |
| [docs/deployment_and_verification.md](docs/deployment_and_verification.md) | Deployment guide, regression matrix, and live verification evidence |
| [docs/runbook.md](docs/runbook.md) | Operational runbook and DLQ/alarm response |
| [docs/adr/](docs/adr/) | Architecture Decision Records |
