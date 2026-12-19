# NightShield Architecture

## 1. Product goal

NightShield is a privacy-first journey monitoring and safety escalation
platform for people travelling alone, particularly during late hours. A
traveller creates a journey, chooses check-in intervals and trusted
contacts, and may optionally share live location for a limited period.
If a check-in is missed, the platform sends reminders and follows a
configurable escalation policy.

A missed check-in is an indication of non-response, not proof of danger.
Notifications must use careful language and must not claim that an
incident has occurred.

## 2. Architecture principles

-   Serverless-first, event-driven, and cost-conscious.
-   Every time-based action is safe under at-least-once delivery.
-   DynamoDB conditional writes are the source of truth for journey
    state.
-   Every externally visible notification has a durable event record.
-   Location collection and sharing are explicit, time-limited, and
    revocable.
-   Authentication is required for traveller actions; public share links
    expose only explicitly approved fields.
-   No direct emergency-services dispatch in the initial release. SOS
    and escalation notify user-designated contacts.
-   Infrastructure is reproducible from code and deployable to a fresh
    AWS account.

## 3. High-level AWS architecture

``` text
Traveller PWA / Android App / Trusted Contact Web View
                |
          HTTPS / WSS
                |
       Amazon API Gateway
         |            |
      Cognito      Push Token API (`/me/devices`)
         |
   AWS Lambda functions
         |
   +-----+--------------------+
   |                          |
DynamoDB                 EventBridge Scheduler
   |                          |
   |                    Deadline / reminder events
   |                          |
   +--------------------> Reminder / Deadline / Escalation Lambdas
                              |
              +---------------+---------------+
              |                               |
       Notification Outbox             Amazon SNS (FCM)
              |                               |
     Outbox Dispatcher Lambda          Android Push Alerts
              |                               ^
         Amazon SES / SNS                     | (Trusted Contact App Push via FCM)
              |-------------------------------+
Email / SMS / App Push to verified trusted contacts

CloudWatch Logs, Metrics, Alarms, X-Ray
AWS SAM / CloudFormation for infrastructure
GitHub Actions for CI and controlled deployment
```

### Core services

  -----------------------------------------------------------------------
  Service                             Responsibility
  ----------------------------------- -----------------------------------
  API Gateway HTTP API                Authenticated REST endpoints

  Amazon Cognito                      User sign-up, sign-in and JWT
                                      identity

  AWS Lambda                          API handlers and asynchronous
                                      workers

  DynamoDB                            Users, contacts, journeys,
                                      check-ins, shares, event records

  EventBridge Scheduler               One-time reminder and deadline
                                      events

  SNS                                 SMS/email delivery to
                                      verified/configured destinations

  SQS + DLQ (recommended)             Durable notification dispatch and
                                      failure isolation

  CloudWatch                          Logs, metrics, alarms and
                                      operational visibility

  AWS SAM                             Infrastructure as code and
                                      repeatable deployment

  Secrets Manager / SSM               Runtime secrets and configuration
                                      where required
  -----------------------------------------------------------------------

Use separate Lambda functions by responsibility rather than one
oversized function. Keep functions small and independently testable.

## 4. Application components

### Frontend

Build a responsive Progressive Web App (PWA) using React, TypeScript and
a modern build tool. It should work well on mobile screens and support
installability. The PWA is not a substitute for native background
location guarantees: browser background execution and push delivery vary
by platform.

### Native Android Client (`mobile/`)

Extend NightShield with a native Android application built with React
Native, Expo, TypeScript, Expo Router, and EAS Build connecting to the
exact same API Gateway endpoints, Cognito User Pool, and DynamoDB
state:

-   **Secure Auth & Session:** `amazon-cognito-identity-js` + encrypted
    `expo-secure-store` storage with automatic refresh-token rotation and
    `401` re-authentication recovery.
-   **Background Location & Privacy:** Opt-in, two-step foreground then
    background Android permissions (`expo-location` +
    `expo-task-manager`) running an explicit Android Foreground Service
    notification during active consented journeys; automatically stops on
    consent revocation, journey completion, or `409` server state change
    from Web. Never claims uninterrupted tracking if OEM battery saver or
    OS restrictions suspend execution.
-   **Notifications & Remote FCM Push:** Registers per-device Android FCM
    tokens via Firebase + AWS SNS Platform Application (`POST /me/devices`,
    `DELETE /me/devices/{deviceId}`) for multi-device traveller push
    alerts (`CHECKIN_REMINDER`, `JOURNEY_OVERDUE`, `ESCALATION_STARTED`),
    with local scheduled `expo-notifications` reminders as an optional
    offline fallback. **The AWS backend remains the single source of truth
    for deadlines and escalation—never depend on Android push wake-up to
    trigger safety workflows.**

Primary screens: - Landing page and safety explanation. - Sign-up /
sign-in. - Traveller dashboard with active journey. - Create journey
flow. - Active journey screen with next check-in countdown. - Check-in
confirmation and safe-arrival action. - Trusted contacts management. -
Temporary share-link management. - SOS confirmation and activation. -
Journey history. - Public trusted-contact tracking page. - Accessible
error, loading, empty and offline states.

### Backend domains

1.  Identity and profile.
2.  Trusted contacts and verification.
3.  Journey lifecycle.
4.  Check-in lifecycle.
5.  Scheduler orchestration.
6.  Escalation policy.
7.  Notification outbox and delivery tracking.
8.  Temporary share-link access.
9.  Location ingestion and privacy controls.
10. Operational health and audit events.

## 5. Journey state machine

Allowed journey states:

-   `DRAFT`
-   `ACTIVE`
-   `OVERDUE`
-   `ESCALATING`
-   `SAFE`
-   `CANCELLED`
-   `EXPIRED`

Typical transitions:

``` text
DRAFT -> ACTIVE
ACTIVE -> SAFE
ACTIVE -> CANCELLED
ACTIVE -> OVERDUE
ACTIVE/OVERDUE -> ESCALATING (explicit SOS trigger)
OVERDUE -> ACTIVE          (traveller checks in; if policy permits)
OVERDUE -> ESCALATING
ESCALATING -> ACTIVE       (traveller responds or cancels false-alarm SOS; policy permits)
ESCALATING -> SAFE
ESCALATING -> CANCELLED    (authorized cancellation / false-alarm resolution)
ACTIVE/OVERDUE/ESCALATING -> EXPIRED
```

See [api_contract.md](api_contract.md) for the complete frozen state transition matrix, escalation stage rules, and SOS/false-alarm behavior.

Implement transitions in a domain/service layer with explicit
allowed-transition checks. Never let arbitrary API payloads set a
journey status.

Each journey has a monotonically increasing `version`. Scheduler
payloads include the expected version and check-in/deadline identifier.
A stale event must be ignored.

## 6. Check-in and escalation flow

1.  Traveller creates a journey with destination, expected arrival,
    check-in interval, grace period, trusted contacts and
    location-sharing choice.
2.  Backend validates inputs and creates the journey as `ACTIVE`.
3.  Backend creates a check-in record and a one-time EventBridge
    Scheduler reminder/deadline schedule.
4.  At reminder time, a reminder event is placed into the notification
    pipeline if the check-in is still pending.
5.  At deadline, the deadline processor performs a conditional DynamoDB
    update using journey status, version and check-in status.
6.  If the condition fails, the event is stale or duplicated and exits
    successfully without sending another alert.
7.  If the condition succeeds, the journey becomes `OVERDUE`; a
    notification outbox record is written.
8.  The escalation policy schedules the next escalation step. If the
    traveller still does not respond, trusted contacts are notified
    according to the configured policy.
9.  A check-in or safe-arrival action updates state and invalidates
    outstanding schedules through version/state checks. Best-effort
    schedule deletion reduces noise, but correctness must not depend on
    deletion succeeding.

### Reliability rules

-   Assume EventBridge Scheduler and Lambda delivery can be repeated.
-   Use deterministic event IDs and conditional writes.
-   Use an outbox record with `PENDING`, `SENDING`, `SENT`, `FAILED`
    states.
-   Dispatcher claims records conditionally and uses bounded retries
    with backoff.
-   Configure an SQS dead-letter queue for messages that exhaust
    retries.
-   Record provider message IDs and delivery outcomes when available.
-   Do not promise exactly-once SMS delivery; design for at-least-once
    processing and minimize duplicates.
-   Acknowledge that a provider may accept a message while the client
    times out. Use stable notification IDs and document this ambiguity.

## 7. Location and temporary sharing

Location is optional. Ask for browser permission only after the user
explicitly enables sharing. Explain what is shared, with whom and for
how long.

-   Store a random high-entropy share token only as a cryptographic
    hash.
-   Put only the opaque token in the URL; never put user IDs or journey
    IDs in the public URL.
-   Apply expiry, revocation and rate limits.
-   Public endpoint returns only allowlisted fields: journey status,
    destination label if approved, last updated time and location only
    if the traveller explicitly enabled it.
-   Never expose contact details, email, phone, internal IDs or journey
    notes.
-   Stop location ingestion when sharing is disabled, journey ends,
    token expires or the user revokes access.
-   Use HTTPS only. Avoid logging raw tokens or precise coordinates.
-   Consider short retention for location points and a deletion
    workflow.
-   Display location freshness clearly; never imply a stale location is
    live.
-   Do not continuously track in the background unless the platform
    genuinely supports it and the user has consented.

## 8. Suggested API surface

All authenticated routes are under `/api/v1`.

  -----------------------------------------------------------------------------------
  Method                  Path                                Purpose
  ----------------------- ----------------------------------- -----------------------
  GET                     `/health/live`                      Process liveness

  GET                     `/health/ready`                     Dependency readiness

  GET                     `/me`                               Current profile

  PATCH                   `/me`                               Update
                                                              profile/preferences

  GET/POST                `/contacts`                         List/add trusted
                                                              contacts

  POST                    `/contacts/{id}/verify`             Verify contact
                                                              challenge

  DELETE                  `/contacts/{id}`                    Remove contact

  POST                    `/journeys`                         Create journey

  GET                     `/journeys`                         List journeys

  GET                     `/journeys/{id}`                    Get journey

  POST                    `/journeys/{id}/start`              Start a draft journey
                                                              if draft flow is used

  POST                    `/journeys/{id}/check-ins`          Confirm check-in

  POST                    `/journeys/{id}/safe-arrival`       Mark safe arrival

  POST                    `/journeys/{id}/cancel`             Cancel journey

  POST                    `/journeys/{id}/sos`                Trigger SOS

  POST                    `/journeys/{id}/location`           Submit location point

  POST                    `/journeys/{id}/shares`             Create temporary share

  GET                     `/journeys/{id}/shares`             List journey shares

  DELETE                  `/journeys/{id}/shares/{shareId}`   Revoke share

  GET                     `/public/shares/{token}`            Read allowlisted shared
                                                              journey

  GET                     `/journeys/{id}/events`             Journey timeline
  -----------------------------------------------------------------------------------

Use Cognito JWT authorizers on private routes. The backend must derive
the user identity from validated claims, never trust a client-supplied
owner ID.

## 9. Security controls

-   Cognito JWT validation at API Gateway and authorization checks in
    the service layer.
-   Per-user ownership checks on every journey/contact operation.
-   Least-privilege IAM roles per Lambda.
-   Encryption at rest and in transit.
-   DynamoDB point-in-time recovery for production-like environments.
-   API throttling and payload size limits.
-   Input validation, output allowlists and safe error messages.
-   Share-token hashing, expiry, revocation and rate limiting.
-   No secrets in source control or frontend bundles.
-   No sensitive data in logs; redact phone numbers, tokens and
    coordinates.
-   Audit events for SOS, share creation/revocation and journey state
    changes.
-   Threat model and abuse cases documented before public demo.

## 10. Observability

Structured logs should include `request_id`, `journey_id` (internal
only), `event_id`, `notification_id`, function name and outcome. Never
log raw share tokens or precise location.

Metrics: - `JourneysCreated` - `CheckInsReceived` - `MissedCheckIns` -
`EscalationsTriggered` - `NotificationsQueued` - `NotificationsSent` -
`NotificationsFailed` - `StaleSchedulerEventsIgnored` -
`SchedulerInvocationLag` - `LocationUpdatesAccepted`

Alarms: - DLQ message count above zero. - Notification failures above
threshold. - Lambda errors/throttles. - API 5xx rate. - Deadline
processor latency. - Outbox backlog age.

## 11. Deployment environments

Use `dev`, `staging` and `prod` configuration separation. Start with a
personal AWS dev account and strict budget alarms. Use AWS SAM templates
and parameterized environment values. Never commit credentials.
Production deployment requires a manual approval gate.

## 12. Explicit non-goals for initial release

-   Automatic police/ambulance dispatch.
-   Guaranteed background GPS on every phone/browser.
-   AI claims that a traveller is in danger.
-   Public social network or unrestricted live tracking.
-   Guaranteed exactly-once external SMS delivery.

These constraints should be clearly explained in the product UI and
demo.
