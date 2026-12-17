import { StatusCard } from "../components/StatusCard";

export function LandingPage() {
  return (
    <div className="ns-grid" style={{ gap: "1.25rem" }}>
      <section className="ns-card">
        <span className="ns-badge ns-badge-ok">Milestone 1 Foundation</span>
        <h1 style={{ marginTop: "0.75rem", marginBottom: "0.5rem" }}>
          Privacy-first solo journey monitoring
        </h1>
        <p className="ns-muted" style={{ marginTop: 0 }}>
          NightShield helps solo travellers schedule timed check-ins with verified trusted
          contacts and share temporary, revocable journey status links.
        </p>
      </section>

      <div className="ns-grid ns-grid-2">
        <section className="ns-card" aria-labelledby="how-it-works-heading">
          <h2 id="how-it-works-heading" style={{ marginTop: 0, fontSize: "1.125rem" }}>
            How NightShield Works
          </h2>
          <ul className="ns-list">
            <li>Choose verified trusted contacts before starting a journey.</li>
            <li>Confirm scheduled check-ins before the timer deadline passes.</li>
            <li>
              Missed check-ins trigger calm, non-alarmist follow-ups rather than assuming danger.
            </li>
            <li>Optional location sharing requires explicit consent and can be revoked anytime.</li>
          </ul>
        </section>

        <section className="ns-card" aria-labelledby="safety-limits-heading">
          <h2 id="safety-limits-heading" style={{ marginTop: 0, fontSize: "1.125rem" }}>
            Important Safety Limitations
          </h2>
          <ul className="ns-list">
            <li>
              <strong>No emergency services dispatch:</strong> NightShield notifies your designated
              contacts only and does not replace local emergency numbers (e.g. 112 / 911).
            </li>
            <li>
              <strong>Browser PWA constraints:</strong> Mobile browsers may suspend background GPS
              and timers when locked; check-in deadlines are enforced server-side.
            </li>
            <li>
              <strong>Demo / mock mode active:</strong> Real SMS notifications are disabled during
              local development and testing.
            </li>
          </ul>
        </section>
      </div>

      <StatusCard />
    </div>
  );
}
