import { evaluateJourneyRisk } from "../domain/riskIndicators";
import type { Journey } from "../types/api";

interface RiskIndicatorCardProps {
  journey: Journey;
  isLocationStale?: boolean;
}

export function RiskIndicatorCard({ journey, isLocationStale = false }: RiskIndicatorCardProps) {
  const risk = evaluateJourneyRisk(journey, { isLocationStale });

  return (
    <section className="ns-card" aria-labelledby="risk-indicator-heading">
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          gap: "0.75rem",
          flexWrap: "wrap",
        }}
      >
        <h2 id="risk-indicator-heading" style={{ margin: 0, fontSize: "1.125rem" }}>
          Rule-Based Risk Status
        </h2>
        <span className={`ns-badge ${risk.badgeClass}`}>{risk.level}</span>
      </div>

      <p style={{ margin: "0.6rem 0 0.35rem", fontWeight: 600 }}>{risk.headline}</p>
      <ul className="ns-list">
        {risk.reasons.map((reason) => (
          <li key={reason} className="ns-muted" style={{ fontSize: "0.9rem" }}>
            {reason}
          </li>
        ))}
      </ul>
    </section>
  );
}
