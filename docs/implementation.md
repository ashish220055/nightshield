# NightShield Implementation Plan

## 1. Delivery objective

Deliver a working, deployed and demonstrable personal safety PWA backed
by AWS serverless services. The implementation must be completed in
verified milestones. Do not skip tests, silently change architecture or
claim a feature works without evidence.

## 2. Fixed technology choices

### Frontend

-   React + TypeScript
-   Vite
-   Responsive PWA
-   React Router
-   TanStack Query or a similarly maintained server-state library
-   A consistent component system and accessible design tokens
-   Browser Geolocation API only after explicit opt-in

### Backend and cloud

-   AWS API Gateway HTTP API
-   Amazon Cognito
-   AWS Lambda (Python 3.12 or currently supported runtime)
-   DynamoDB
-   EventBridge Scheduler
-   SNS for SMS/email where configured and verified
-   SQS + DLQ for durable notification dispatch
-   CloudWatch Logs, metrics and alarms
-   AWS SAM / CloudFormation
-   GitHub Actions

Use boto3 with clear repository/service boundaries. Use Pydantic or
equivalent validation for request/response models. Pin dependencies and
runtime versions.

## 3. Repository structure

``` text
nightshield/
  frontend/
    src/
      app/
      components/
      features/
      pages/
      hooks/
      services/
      types/
      styles/
    public/
    tests/
  backend/
    src/
      handlers/
      domain/
      services/
      repositories/
      models/
      integrations/
      shared/
    tests/
      unit/
      integration/
      contract/
  infra/
    template.yaml
    parameters/
    policies/
  docs/
    architecture.md
    database_design.md
    implementation.md
    antigravity_instruction.md
    threat_model.md
    api_contract.md
    runbook.md
  .github/workflows/
  README.md
  .gitignore
```

Adjust only when there is a clear engineering reason and update the docs
before implementation.

## 4. Milestone process

For every milestone: 1. Antigravity inspects the existing repository and
reports current state. 2. Antigravity proposes the exact scope, files,
design and tests. 3. Stop and wait for user approval. 4. Implement only
the approved milestone. 5. Run tests and report actual commands and
outputs. 6. Explain manual verification steps and wait for user
confirmation. 7. Update docs and record known limitations. 8. User
reviews and commits the milestone. 9. Only then begin the next
milestone.

Do not implement future milestones "to save time." No broad refactors
without approval.

## 5. Milestones

### M0 --- Repository and architecture freeze

Deliver: - Repository inspection report. - Confirmed architecture and
service boundaries. - Final state machine and API contract. - Threat
model draft. - AWS account/region/runtime assumptions. - Cost and
service-quota checklist. - Architecture decision records for important
trade-offs.

Acceptance: - User approves the design. - No application code beyond
minimal scaffolding.

### M1 --- Project foundation and local development

Deliver: - Frontend and backend skeleton. - Formatting, linting, type
checking and tests. - Environment configuration and safe
`.env.example`. - Local mock adapters for AWS-dependent services. - CI
workflow for lint/test/build. - README with local setup.

Acceptance: - Clean install and local startup documented. - CI passes. -
No secrets committed.

### M2 --- AWS infrastructure and identity

Deliver: - SAM template for API Gateway, Lambda, Cognito, DynamoDB and
IAM. - Separate dev configuration. - Cognito sign-up/sign-in flow. -
JWT-protected `/me` endpoint. - Health endpoints and structured logging.

Acceptance: - Deploy from a clean environment using documented
commands. - Valid token succeeds; invalid/expired token is rejected. -
IAM policies are least-privilege. - No hard-coded account IDs/secrets.

### M3 --- Profiles and trusted contacts

Deliver: - Profile read/update. - Add/list/remove contacts. - Contact
verification flow (SMS/email challenge using approved provider path). -
Verified/unverified UI states. - Input validation and abuse throttling.

Acceptance: - Unverified contacts cannot receive escalation messages. -
Ownership tests pass. - Verification expiry and replay tests pass.

### M4 --- Journey lifecycle

Deliver: - Create/list/get journey. - Start, cancel and safe-arrival
actions. - Journey state machine and validation. - Active journey
guard. - Idempotency for journey creation and state-changing
operations. - Journey history UI.

Acceptance: - Only valid state transitions succeed. - A user cannot
accidentally create concurrent active journeys if policy permits one at
a time. - Unauthorized cross-user access is rejected. - Duplicate
requests do not create duplicate journeys.

### M5 --- Check-in engine and scheduler

Deliver: - Create check-in deadlines. - EventBridge Scheduler
integration. - Reminder and deadline processor Lambdas. - Journey
versioning and stale-event protection. - Check-in confirmation endpoint
and countdown UI. - Scheduler cleanup on safe arrival/cancel where
possible.

Acceptance: - Confirming a check-in prevents its deadline event from
escalating. - Duplicate scheduler invocation causes no duplicate state
transition. - Old schedule event cannot affect a newer check-in. - Test
early, on-time, late and stale events with a controllable clock.

### M6 --- Notification reliability and escalation

Deliver: - Notification outbox. - SQS dispatch queue and DLQ. - SNS
adapter and approved message templates. - Retry/backoff and delivery
status tracking. - Escalation policy configuration. - Contact
notification history.

Acceptance: - Failed provider call is retried within configured
limits. - Exhausted retries reach DLQ and create an observable
failure. - Duplicate events do not create duplicate outbox records. - UI
and messages distinguish "missed check-in / unable to reach traveller"
from confirmed emergency. - Demo mode exists for judges without sending
real SMS.

### M7 --- Temporary location sharing

Deliver: - Explicit location consent UX. - Location ingestion
endpoint. - Token generation, hashing, expiry and revocation. - Public
tracking page with strict allowlist. - Location freshness and accuracy
display. - Rate limits and retention policy.

Acceptance: - Raw token is never stored. - Expired/revoked token cannot
read data even before TTL cleanup. - Public endpoint exposes no private
profile/contact fields. - Location updates stop after consent is
disabled or journey ends. - Test permission denied, unavailable location
and stale location.

### M8 --- SOS, risk indicators and product polish

Deliver: - SOS action with confirmation / accidental activation guard. -
Immediate outbox notification to verified contacts. - Journey timeline
and status indicators. - Clear safety guidance and emergency
limitations. - Responsive PWA polish, accessibility and
empty/error/offline states. - Optional risk indicators based only on
transparent rules (e.g. overdue, stale location), not unsupported AI
claims.

Acceptance: - SOS is idempotent and auditable. - User can cancel a false
alarm with clear follow-up messaging. - Mobile and desktop flows pass
manual checks. - All user-facing copy is accurate and non-alarmist.

### M9 --- Observability, security and resilience

Deliver: - CloudWatch dashboards, metrics and alarms. - Threat model
finalized. - Rate limiting, authorization audit and log redaction. -
Dependency and static security checks. - Failure-injection tests for
scheduler, DynamoDB and SNS/SQS paths. - Data deletion and share
revocation tests.

Acceptance: - No critical/high unresolved security findings without
documented mitigation. - DLQ and notification backlog are visible. -
Logs contain correlation IDs but no secrets or precise location. -
Recovery/runbook steps are tested.

### M9.5 --- Native Android Application (6 Sub-Phases)

Deliver across 6 gated sub-phases (`mobile/` + minimal backend FCM/device
support) **before executing M10**:

1. Mobile architecture, docs alignment, `SubmitLocationRequest.source`, and Expo Router scaffold.
2. Cognito SRP/refresh authentication + encrypted `expo-secure-store` + mock parity.
3. Full journey, check-in countdown, contacts, history, and Web<->Android state sync.
4. SOS confirmation/false-alarm UX + multi-device FCM remote push via AWS SNS Platform Application (`DeviceTokens`, `POST/DELETE /me/devices`, token refresh/expiry handling) + local reminder fallback.
5. Android background location foreground service (`expo-location` + `expo-task-manager`), 2-stage permissions, auto-stop on revocation/terminal state, and temporary share-link management.
6. Mobile UI polish, EAS Build (`development`/`preview` APK profiles), Android setup guide, and real Android device + Web cross-platform testing.

Acceptance: - Same AWS backend, Cognito User Pool, and API endpoints power Web & Android seamlessly. - Multi-device FCM tokens register, refresh, disable cleanly on `EndpointDisabled`/logout, and backend remains the sole deadline/escalation engine. - Background location & push notifications are only marked real-device-verified after testing on physical Android hardware.

Status: All 6 sub-phases of **M9.5** are implemented and automated-verified; Expo Go flows were verified live on physical Android hardware (`A015`, Android 16 via wireless ADB). See `docs/android_setup.md` for EAS Dev Build APK + Firebase FCM + AWS SNS setup required for final physical push/background-GPS verification in M10.

### M10 --- Deployment, demo and final verification

Deliver: - Production-like AWS deployment instructions. - GitHub Actions
CI and gated deployment. - Demo mode and seed/demo scenario. -
Architecture diagram and API documentation. - README with screenshots,
live demo link (only if actually deployed), setup, costs and
limitations. - Benchmark/reliability report using measured results
only. - Final end-to-end regression report.

Acceptance: - Fresh deployment follows docs. - Full traveller-to-contact
demo works. - All tests pass. - No fake metrics, fake links or
unverified claims. - User approves final release and tags the version.

Status: **M10** implementation and local/device verification complete — see `docs/deployment_and_verification.md` for architecture diagram, AWS SAM + `.github/workflows/deploy.yml` deployment steps, measured `scripts/demo_and_benchmark.py` latencies, and final regression matrix. Live AWS stack deployment awaits user execution/approval.

## 6. Required test strategy

### Unit tests

-   State transitions.
-   Deadline calculation and timezone conversion.
-   Escalation policy.
-   Idempotency key behavior.
-   Share token hashing/expiry/revocation.
-   Input validation and notification templates.

### Integration tests

-   DynamoDB repository behavior (use DynamoDB Local or AWS test
    resources).
-   Cognito JWT authorization.
-   Scheduler creation/deletion and event payload contract.
-   SQS retry/DLQ behavior.
-   SNS adapter with mocked provider responses.
-   Public share endpoint authorization.

### End-to-end tests

1.  Register/sign in.
2.  Add and verify trusted contact.
3.  Create journey.
4.  Receive/confirm check-in.
5.  Simulate missed check-in.
6.  Verify reminder and escalation.
7.  Open temporary tracking link.
8.  Revoke link and verify access denied.
9.  Trigger SOS in demo mode.
10. Mark safe and verify pending events no longer change the journey.

Never use real emergency contacts for automated test runs. Use test
destinations and a visible demo mode.

## 7. Operational and cost guardrails

-   Set AWS Budget alerts before deployment.
-   Use a dedicated dev environment and delete unused
    schedules/resources.
-   Use DynamoDB on-demand during development.
-   Set Lambda timeouts, memory and concurrency deliberately.
-   Add API throttling and SMS spending limits/guardrails.
-   Confirm SNS SMS origination/registration and destination-country
    support before relying on SMS in India.
-   Keep real SMS disabled by default until sender configuration,
    compliance and spending controls are verified.
-   Provide a simulated notification provider for local development and
    judging.
-   Avoid always-on infrastructure where serverless services suffice.

## 8. Definition of done for every feature

A feature is not done until: - Code is implemented within approved
scope. - Automated tests pass. - Failure paths are tested. -
Authorization and privacy are tested. - UI loading/error/empty states
exist. - Documentation is updated. - Actual test output is reported. -
User manually verifies the behavior. - User commits the milestone.

## 9. Final demo scenario

Use a controlled demo account and simulated time: 1. Traveller signs in
and adds a verified demo contact. 2. Traveller creates a journey with a
short check-in interval. 3. Contact opens the temporary share link. 4.
Traveller confirms one check-in. 5. Demo clock advances past the next
deadline. 6. System records missed check-in and queues a reminder. 7. No
response is simulated; escalation notification is delivered to the demo
contact. 8. Contact sees the accurate "missed check-in" status. 9.
Traveller triggers SOS in demo mode. 10. Traveller marks safe; share
link is revoked and the journey timeline records the outcome.

This demonstrates the core system without creating a real emergency or
sending uncontrolled messages.
