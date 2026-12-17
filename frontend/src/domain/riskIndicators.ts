import type { Journey } from "../types/api";

export type RiskLevel = "LOW" | "ELEVATED" | "HIGH";

export interface JourneyRiskSummary {
  level: RiskLevel;
  badgeClass: "ns-badge-ok" | "ns-badge-warn" | "ns-badge-danger";
  headline: string;
  reasons: string[];
}

export interface RiskEvaluationOptions {
  isLocationStale?: boolean;
  nowMs?: number;
}

/**
 * Deterministic, transparent safety-state summary driven strictly by journey rules
 * (check-in state, escalation stage, expected arrival, and location freshness).
 */
export function evaluateJourneyRisk(
  journey: Journey,
  options: RiskEvaluationOptions = {},
): JourneyRiskSummary {
  const nowMs = options.nowMs ?? Date.now();
  const isLocationStale = Boolean(options.isLocationStale);

  if (journey.status === "ESCALATING") {
    return {
      level: "HIGH",
      badgeClass: "ns-badge-danger",
      headline: `High Attention — Escalation Stage ${Math.max(1, journey.escalation_level)}`,
      reasons: [
        "Journey is in ESCALATING state (SOS triggered or missed check-in escalated).",
        "Verified trusted contacts are being notified with non-alarmist or SOS status.",
      ],
    };
  }

  if (journey.status === "OVERDUE") {
    const reasons = [
      "Scheduled check-in deadline passed; grace window countdown is running.",
    ];
    if (journey.location_sharing_enabled && isLocationStale) {
      reasons.push("Opt-in location reading is stale (>3 minutes since last update).");
    }
    return {
      level: "ELEVATED",
      badgeClass: "ns-badge-warn",
      headline: "Elevated Attention — Check-In Overdue",
      reasons,
    };
  }

  if (journey.status === "ACTIVE") {
    const elevatedReasons: string[] = [];
    const expectedMs = Date.parse(journey.expected_arrival_at);
    if (!Number.isNaN(expectedMs) && nowMs > expectedMs) {
      elevatedReasons.push("Current time is past the expected arrival time.");
    }
    if (journey.location_sharing_enabled && isLocationStale) {
      elevatedReasons.push("Opt-in location reading is stale (>3 minutes since last update).");
    }
    if (elevatedReasons.length > 0) {
      return {
        level: "ELEVATED",
        badgeClass: "ns-badge-warn",
        headline: "Elevated Attention",
        reasons: elevatedReasons,
      };
    }

    const dueMs = journey.next_checkin_due_at ? Date.parse(journey.next_checkin_due_at) : NaN;
    const dueSoon = !Number.isNaN(dueMs) && dueMs - nowMs <= 120_000 && dueMs >= nowMs;
    return {
      level: "LOW",
      badgeClass: "ns-badge-ok",
      headline: dueSoon ? "On Schedule (Check-In Due Soon)" : "On Schedule",
      reasons: [
        dueSoon
          ? "Next check-in deadline is within 2 minutes."
          : "Active check-ins are on schedule and within normal bounds.",
      ],
    };
  }

  if (journey.status === "DRAFT") {
    return {
      level: "LOW",
      badgeClass: "ns-badge-ok",
      headline: "Prepared (Draft)",
      reasons: ["Monitoring has not started yet; timers begin when you start the journey."],
    };
  }

  return {
    level: "LOW",
    badgeClass: "ns-badge-ok",
    headline: `Closed (${journey.status})`,
    reasons: [`Journey ended in terminal state ${journey.status}.`],
  };
}
