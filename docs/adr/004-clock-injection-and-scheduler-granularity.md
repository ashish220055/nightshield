# ADR 004: Injected Clock Abstraction and EventBridge Scheduler Granularity

- **Status:** Accepted (M0)
- **Context:** EventBridge Scheduler one-time schedules (`at(yyyy-mm-ddThh:mm:ss)`) operate at 1-minute resolution windows and cannot reliably guarantee sub-minute precision for rapid unit/integration tests or short live demos. Meanwhile, stale or duplicate schedule invocations must never corrupt journey state.
- **Decision:**
  1. Inject a `Clock` dependency (`utc_now()`) into all domain and service modules (`JourneyService`, `CheckInService`, `EscalationService`, `ShareService`) so tests and controlled demos can advance simulated time deterministically.
  2. Include `event_id`, `journey_id`, `checkin_id`, `expected_journey_version`, `event_type`, and `scheduled_for` in every EventBridge Scheduler payload, and configure `ActionAfterCompletion: DELETE`.
  3. In `DeadlineProcessorLambda`, always re-read `Journeys` and `CheckIns` from DynamoDB and perform conditional updates requiring matching `version` and `PENDING` check-in status. Never rely on `delete_schedule` succeeding as the correctness guarantee.
- **Consequences:**
  - Early, on-time, late, duplicate, and stale scheduler events are 100% unit- and integration-testable without sleeping.
  - In live AWS environments, check-in intervals and grace periods should respect >= 60-second minimums aligned with EventBridge Scheduler granularity.
