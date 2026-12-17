# NightShield

**NightShield** is a privacy-first personal safety and journey monitoring Progressive Web App (PWA) backed by an event-driven AWS serverless architecture.

Travellers create journeys with check-in intervals, grace periods, and verified trusted contacts, with optional time-limited location sharing and public tracking links. If a check-in is missed, NightShield sends non-alarmist reminders and follows an idempotent escalation workflow.

> **Important Scope Notice:** NightShield notifies user-designated verified contacts only. It does **not** dispatch police/ambulance services and does **not** guarantee continuous background GPS across all mobile browsers.

---

## Current Status: Milestone 0 (Repository & Architecture Freeze)

- **Target AWS Region:** `ap-south-1` (Mumbai)
- **Frontend Stack:** React, TypeScript, Vite, Responsive PWA
- **Backend Stack:** Python 3.12, AWS Lambda, API Gateway HTTP API, Amazon Cognito, DynamoDB, EventBridge Scheduler, SQS + DLQ, SNS (mocked by default), CloudWatch
- **IaC & CI/CD:** AWS SAM / CloudFormation, GitHub Actions

---

## Documentation

| Document | Purpose |
| :--- | :--- |
| [docs/architecture.md](docs/architecture.md) | High-level AWS architecture, domains, state machine overview, security & observability |
| [docs/database_design.md](docs/database_design.md) | DynamoDB tables, keys, GSIs, conditional-write rules, TTL & privacy |
| [docs/api_contract.md](docs/api_contract.md) | Frozen `/api/v1` endpoints, request/response schemas, error envelope, state transition matrix |
| [docs/threat_model.md](docs/threat_model.md) | STRIDE threat model, abuse cases, mitigations, and residual risks |
| [docs/aws_assumptions_and_costs.md](docs/aws_assumptions_and_costs.md) | `ap-south-1` assumptions, cost guardrails, and service-quota checklist |
| [docs/implementation.md](docs/implementation.md) | Milestone-by-milestone delivery roadmap (M0–M10) |
| [docs/antigravity_instruction.md](docs/antigravity_instruction.md) | Engineering protocol, reliability, safety, and Git rules |
| [docs/adr/](docs/adr/) | Architecture Decision Records |
