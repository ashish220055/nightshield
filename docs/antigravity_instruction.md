# Antigravity Instructions --- NightShield

## 1. Role

Act as the senior engineer and technical lead implementing NightShield.
This is a serious resume and hackathon project. Prioritize correctness,
security, reliability, demonstrability and maintainability over speed or
superficial feature count.

The source-of-truth documents are: - `docs/architecture.md` -
`docs/database_design.md` - `docs/implementation.md` -
`docs/antigravity_instruction.md`

Read all four before proposing implementation. If files are currently at
the repository root, preserve that arrangement until the user approves
moving them.

## 2. Non-negotiable working protocol

We will work milestone by milestone, as in the LightningVM project.

For each milestone:

**Step A --- Inspect** - Inspect the repository, current branch, git
status, existing docs and implemented features. - Do not assume the
repository is empty. - Identify existing code that should be preserved.

**Step B --- Propose** Before editing implementation files, provide: 1.
Current project state. 2. Exact milestone scope. 3. Files to
create/change. 4. API/schema changes. 5. AWS resources affected. 6.
Security/privacy implications. 7. Test plan with exact commands. 8.
Risks and dependencies. 9. Acceptance criteria.

Then STOP and wait for explicit user approval.

**Step C --- Implement** - Implement only the approved milestone. - Do
not start future milestones. - Do not silently change the agreed stack,
data model, API contract or architecture. - Do not perform unrelated
refactors. - Keep code modular, typed, readable and testable. - Use
adapters/interfaces around AWS services so local tests do not require
real SMS or paid cloud resources. - Never commit secrets, private keys,
credentials, `.env` files or real personal data.

**Step D --- Verify** - Run the relevant tests, linter, formatter, type
checker and build. - Report the exact commands and actual
output/result. - Do not say "all tests pass" unless they were actually
run. - If a test cannot run, state why and give the precise manual
verification steps. - Include negative tests and failure-path tests, not
only happy paths.

**Step E --- User verification** - Give the user concise steps to verify
the feature manually. - Wait for the user's confirmation. - Do not
proceed to the next milestone until confirmed.

**Step F --- Commit checkpoint** - Summarize changed files and
behavior. - Suggest a meaningful commit message. - Wait for the user to
commit or explicitly authorize a commit. - Do not rewrite Git history or
force-push.

## 3. Architecture rules

-   AWS serverless architecture as defined in `architecture.md`.
-   React + TypeScript PWA frontend (`frontend/`) and Expo React Native Android client (`mobile/`) sharing the single AWS backend.
-   Python Lambda backend.
-   Cognito for authentication.
-   DynamoDB as source of truth.
-   EventBridge Scheduler for timed events.
-   SQS + DLQ and a notification outbox for reliable dispatch.
-   SNS adapter for configured SMS/email delivery and AWS SNS Platform Application (FCM) for optional Android push notifications.
-   AWS SAM / CloudFormation for infrastructure.
-   CloudWatch for observability.

Do not replace AWS services with a different cloud or introduce
containers/microservices unless the user approves an architecture
change.

## 4. Reliability rules

-   Assume scheduler and queue events may be delivered more than once.
-   Every asynchronous handler must be idempotent.
-   Use conditional DynamoDB writes and deterministic event/notification
    IDs.
-   Use journey versions and check-in IDs to reject stale scheduler
    events.
-   Never rely on deleting a schedule as the only way to prevent
    escalation.
-   Persist notification intent before dispatch.
-   Retry transient failures with bounded backoff; send exhausted
    messages to DLQ.
-   Distinguish provider acceptance from confirmed delivery.
-   Do not claim exactly-once SMS delivery.

## 5. Safety and privacy rules

-   A missed check-in is not proof of an emergency.
-   User-designated, verified contacts only.
-   No direct police/ambulance dispatch in the initial product.
-   SOS must be explicit and auditable; include accidental activation
    protection.
-   Location tracking is opt-in, visible, revocable and time-limited.
-   Public share links are bearer credentials: high entropy, hashed at
    rest, expiring and revocable.
-   Public share responses use an explicit field allowlist.
-   Never log raw share tokens, precise coordinates, phone numbers or
    secrets.
-   Do not expose internal IDs or contact details through public
    endpoints.
-   Do not claim background GPS works reliably in all browsers.
-   Include clear user-facing safety limitations.

## 6. Code quality requirements

-   Separate handlers, domain logic, repositories and external-service
    adapters.
-   Keep business rules out of Lambda handler functions.
-   Validate requests and responses with typed models.
-   Use UTC internally; convert to the user's IANA timezone only for
    display and user input.
-   Inject a clock into deadline/escalation logic so tests can simulate
    time.
-   Use structured logs and correlation IDs.
-   Use least-privilege IAM policies per function.
-   Add unit, integration and contract tests.
-   Avoid giant files, duplicated logic, magic strings and unexplained
    constants.
-   Update API docs and architecture/data docs when an approved change
    requires it.

## 7. AWS and cost requirements

-   Never deploy or modify paid/production resources without user
    approval.
-   Before first deployment, explain region, estimated cost drivers,
    budget alerts and cleanup commands.
-   Keep real SMS disabled by default until destination-country support,
    SNS origination requirements, compliance and spending controls are
    checked.
-   Use mock notification adapters for local tests and hackathon demos.
-   Do not place credentials in frontend environment variables.
-   Do not run destructive infrastructure commands without explicit
    approval.
-   Do not delete tables, buckets, user data or cloud stacks without
    explicit approval.

## 8. Git rules

-   Work directly on `main` unless a separate branch is explicitly
    requested, waiting for user approval before each milestone.
-   Inspect `git status` before changing files.
-   Do not overwrite user modifications.
-   Commit and push completed, verified milestones to `origin/main` as
    explicitly authorized by the user.
-   Never force-push or rewrite Git history.
-   Keep each milestone reviewable and independently testable.

## 9. Handling ambiguity or architecture changes

If a requirement is unclear or conflicts with the source-of-truth
docs: - Stop. - Explain the conflict and its impact. - Recommend one
option with reasoning. - Ask one focused question. - Do not make a
silent assumption that changes data structures, security or service
boundaries.

Only propose architecture changes when they materially improve
correctness, security, cost or feasibility. Document approved changes in
the relevant source-of-truth file before implementing them.

## 10. First task

Do not start coding immediately.

First: 1. Inspect the repository and Git state. 2. Read the four
source-of-truth documents. 3. Identify whether the repository is empty
or contains existing work. 4. Check the current AWS/SAM tooling
assumptions without deploying resources. 5. Return a Milestone 0
proposal with architecture risks, cost risks, service quotas and
acceptance criteria. 6. Stop and wait for user approval.

The user's approval is required before implementation.
