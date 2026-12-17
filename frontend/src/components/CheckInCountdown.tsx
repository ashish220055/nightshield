import { useEffect, useState } from "react";
import type { CurrentCheckInSummary, JourneyStatus } from "../types/api";

interface CheckInCountdownProps {
  dueAtIso: string | null;
  status: JourneyStatus;
  currentCheckIn?: CurrentCheckInSummary | null;
  nowMsOverride?: number;
}

function formatDuration(totalSeconds: number): string {
  const abs = Math.max(0, Math.floor(Math.abs(totalSeconds)));
  const mins = Math.floor(abs / 60);
  const secs = abs % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function CheckInCountdown({
  dueAtIso,
  status,
  currentCheckIn,
  nowMsOverride,
}: CheckInCountdownProps) {
  const [nowMs, setNowMs] = useState<number>(() => nowMsOverride ?? Date.now());

  useEffect(() => {
    if (nowMsOverride !== undefined) {
      setNowMs(nowMsOverride);
      return;
    }
    const timer = window.setInterval(() => {
      setNowMs(Date.now());
    }, 1000);
    return () => window.clearInterval(timer);
  }, [nowMsOverride]);

  if (!dueAtIso) {
    return null;
  }

  const targetMs = Date.parse(dueAtIso);
  if (Number.isNaN(targetMs)) {
    return null;
  }

  const diffSeconds = Math.floor((targetMs - nowMs) / 1000);
  const isOverdue = status === "OVERDUE" || status === "ESCALATING" || diffSeconds < 0;
  const seqLabel = currentCheckIn ? `#${currentCheckIn.sequence}` : "";

  return (
    <div
      role="timer"
      aria-live="polite"
      style={{
        marginTop: "0.75rem",
        padding: "0.75rem 1rem",
        borderRadius: "var(--ns-radius-sm)",
        border: `1px solid ${isOverdue ? "var(--ns-warn)" : "var(--ns-border)"}`,
        backgroundColor: isOverdue ? "rgba(251, 191, 36, 0.1)" : "var(--ns-bg-primary)",
      }}
    >
      <div style={{ fontWeight: 700, fontSize: "1rem" }}>
        {isOverdue
          ? `Check-in ${seqLabel} overdue by ${formatDuration(diffSeconds)}`
          : `Next check-in ${seqLabel} due in ${formatDuration(diffSeconds)}`}
      </div>
      <div className="ns-muted" style={{ fontSize: "0.85rem" }}>
        Deadline (UTC): {dueAtIso}
        {currentCheckIn ? ` · Status: ${currentCheckIn.status}` : ""}
      </div>
    </div>
  );
}
