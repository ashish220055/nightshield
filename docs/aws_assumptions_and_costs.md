# AWS Account, Region, Runtime & Cost Assumptions (Frozen M0)

> **Target Region:** `ap-southeast-2` (Sydney; aligned with user's active single-Region AWS project)  
> **Environments:** `dev` (initial), `staging`, `prod` (manual approval gate)

---

## 1. Runtime & Tooling Baseline
| Component | Choice | Notes |
| :--- | :--- | :--- |
| **AWS Region** | `ap-southeast-2` (Sydney) | Primary deployment region for this AWS project; confirm all chosen services (API Gateway HTTP API, Cognito, DynamoDB, EventBridge Scheduler, SQS, SNS, CloudWatch) are available in `ap-southeast-2`. |
| **Lambda Runtime** | `python3.12` | Matches local `.venv` target (`py -3.12`). |
| **IaC Tooling** | AWS SAM (`template.yaml` + `parameters/*.json`) | Reproducible CloudFormation stacks per environment (`nightshield-dev`, etc.). |
| **Frontend Hosting** | Vite + React + TypeScript PWA | Local dev server in M1–M9; S3 + CloudFront or static hosting documented in M10. |

### Local AWS Tooling Prerequisites (Before Milestone 2)
During M0 inspection, `aws` CLI and `sam` CLI were not yet installed and `~/.aws/` had no credentials configured. Before deploying M2:
1. Install **AWS CLI v2** and **AWS SAM CLI** on Windows.
2. Authenticate via `aws login --region ap-southeast-2 --profile nightshield` (browser flow for the new AWS experience) or an IAM user/SSO profile targeting `ap-southeast-2`.
3. Create an **AWS Budget** alert (e.g. \$5 USD monthly threshold with email notifications at 50%, 80%, 100%) in the AWS Billing console **before** running `sam deploy`.

---

## 2. Cost Guardrails & Drivers

1. **Amazon SNS (SMS) — Primary Cost & Compliance Risk:**
   - Sending SMS to Indian numbers (`+91`) via AWS SNS requires **DLT registration** (Entity ID, Header/Sender ID, Template ID) and exiting the SNS SMS Sandbox.
   - **Rule:** Keep `NOTIFICATION_PROVIDER=mock` and `ENABLE_REAL_SMS=false` by default in `dev`, CI, and demos. If SNS SMS is ever tested in sandbox, keep the SNS account monthly spend limit capped (default \$1.00 USD).
2. **Amazon DynamoDB (On-Demand):**
   - Pay-per-request billing incurs zero idle capacity cost.
   - Guardrails: no table `Scan` operations in application code; TTL enabled on `JourneyLocations`, `ShareLinks`, and `IdempotencyRecords`; per-journey rate limit on `/location`.
3. **AWS Lambda & API Gateway HTTP API:**
   - Use HTTP API (`AWS::Serverless::HttpApi`) instead of REST API for lower cost and latency.
   - Set explicit Lambda timeouts (10–30s), memory sizing (256–512 MB), and API Gateway route throttling (`ThrottlingBurstLimit` / `ThrottlingRateLimit`).
4. **EventBridge Scheduler:**
   - One-time schedules use `ActionAfterCompletion: DELETE` so completed journeys do not leave orphaned schedules.
5. **Amazon Cognito:**
   - Use standard User Pool configuration; do **not** enable paid Advanced Security / Threat Protection add-ons in `dev`.
6. **CloudWatch Logs:**
   - Set `RetentionInDays: 14` (or `7`) on all Lambda LogGroups in `dev` so log storage does not grow unbounded.

---

## 3. Service-Quota Verification Checklist (Before M2 / M5 / M6)
- [ ] **AWS Budgets:** Monthly cost alert configured and confirmed via email.
- [ ] **Lambda Concurrent Executions (`ap-southeast-2`):** Check regional unreserved concurrency quota before configuring any reserved concurrency.
- [ ] **Cognito Built-in Email Limit:** Verify daily email limit (~50/day without SES); switch to SES or mock verification if testing volume exceeds sandbox limits.
- [ ] **SNS SMS Sandbox & Spend Limit:** Confirm `ap-southeast-2` SMS sandbox status and spend limit before any non-mock SMS test.
- [ ] **EventBridge Scheduler:** Confirm execution IAM role trust policy (`scheduler.amazonaws.com`) and `ActionAfterCompletion: DELETE`.
