# ADR 001: Separate DynamoDB Tables and Transactional Active-Journey Guard

- **Status:** Accepted (M0)
- **Context:** NightShield needs clear, auditable access patterns across `Users`, `TrustedContacts`, `Journeys`, `CheckIns`, `ShareLinks`, `NotificationOutbox`, `JourneyEvents`, `JourneyLocations`, and `IdempotencyRecords`, plus strict enforcement that a traveller cannot accidentally start concurrent active journeys.
- **Decision:**
  1. Use separate DynamoDB tables (On-Demand capacity) per domain entity rather than a single-table design, prioritizing readability, least-privilege per-Lambda IAM scoping, and independent TTL policies.
  2. Enforce one active journey per user via `TransactWriteItems` across `Journeys` (conditional `attribute_not_exists(journey_id)`) and `Users` (conditional update setting `active_journey_id` only when `attribute_not_exists(active_journey_id)` or `active_journey_id = :null`).
  3. Clear `Users.active_journey_id` atomically when transitioning a journey to terminal states (`SAFE`, `CANCELLED`, `EXPIRED`).
- **Consequences:**
  - Zero extra guard table needed.
  - IAM policies can grant each Lambda access only to the specific tables it needs.
  - If concurrent journeys are ever supported in a future release, `active_journey_id` can evolve into an `active_journey_ids` set or quota check without migrating existing historical journeys.
