# ADR 003: Mock-First Notifications and Destination Verification

- **Status:** Accepted (M0)
- **Context:** NightShield targets deployment in `ap-south-1` (Mumbai) while remaining safe and zero-cost during local development, CI, and hackathon demonstrations. Real SMS in India requires DLT registration, SNS SMS origination configuration, and sandbox exit, and carries real per-message billing and abuse risks.
- **Decision:**
  1. Abstract all outbound notifications behind a `NotificationProvider` interface and contact challenges behind a `ContactVerificationAdapter` interface.
  2. Default `NOTIFICATION_PROVIDER=mock` in local dev, CI, and initial deployed dev stacks. The mock adapter records rendered messages in structured logs / a dev mock-outbox viewer without invoking real SMS gateways.
  3. Real SNS SMS dispatch requires explicit feature flags (`NOTIFICATION_PROVIDER=sns`, `ENABLE_REAL_SMS=true`), verified destination contacts only, and verified SNS spend caps.
  4. Contact verification uses a 6-digit OTP stored as a SHA-256 hash with a 15-minute TTL and max 5 attempts; in mock mode, the challenge is routed to the mock inbox/adapter for verifiable end-to-end testing without sending real SMS.
- **Consequences:**
  - Automated tests and judge demos never send real emergency SMS or incur unexpected carrier charges.
  - Production/staging can enable email or compliant SMS without changing domain or outbox logic.
