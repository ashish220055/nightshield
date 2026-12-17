import { useEffect, useState } from "react";
import { StyleSheet, Text, View } from "react-native";
import type { CurrentCheckInSummary, JourneyStatus } from "../types/api";
import { colors, radii, spacing } from "../theme/tokens";

interface CheckInCountdownProps {
  dueAtIso: string | null;
  status: JourneyStatus;
  currentCheckIn?: CurrentCheckInSummary | null;
}

function formatDuration(seconds: number): string {
  const clamped = Math.max(0, Math.floor(seconds));
  const mins = Math.floor(clamped / 60);
  const secs = clamped % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function CheckInCountdown({
  dueAtIso,
  status,
  currentCheckIn,
}: CheckInCountdownProps) {
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    const timer = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);

  if (status === "ESCALATING") {
    return (
      <View style={[styles.box, styles.boxDanger]}>
        <Text style={[styles.headline, { color: colors.danger }]}>
          Escalation active — confirm check-in or mark safe arrival immediately.
        </Text>
      </View>
    );
  }

  if (status === "OVERDUE") {
    return (
      <View style={[styles.box, styles.boxWarn]}>
        <Text style={[styles.headline, { color: colors.warn }]}>
          Check-in overdue — confirm now before trusted contacts are alerted.
        </Text>
      </View>
    );
  }

  if (!dueAtIso || status !== "ACTIVE") {
    return null;
  }

  const dueMs = Date.parse(dueAtIso);
  const remainingSec = Number.isNaN(dueMs) ? 0 : (dueMs - nowMs) / 1000;
  const dueLocal = Number.isNaN(dueMs) ? dueAtIso : new Date(dueMs).toLocaleTimeString();

  return (
    <View style={styles.box}>
      <Text style={styles.kicker}>
        NEXT CHECK-IN {currentCheckIn ? `#${currentCheckIn.sequence}` : ""}
      </Text>
      <Text style={styles.timer}>
        {remainingSec <= 0 ? "Due now (grace window)" : formatDuration(remainingSec)}
      </Text>
      <Text style={styles.sub}>Deadline: {dueLocal}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  box: {
    backgroundColor: colors.bgPrimary,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.sm,
    padding: spacing.sm,
    gap: 2,
  },
  boxWarn: {
    borderColor: colors.warn,
    backgroundColor: "rgba(251, 191, 36, 0.1)",
  },
  boxDanger: {
    borderColor: colors.danger,
    backgroundColor: "rgba(248, 113, 113, 0.12)",
  },
  kicker: {
    color: colors.textSecondary,
    fontSize: 11,
    fontWeight: "700",
    letterSpacing: 0.6,
  },
  timer: {
    color: colors.accent,
    fontSize: 28,
    fontWeight: "800",
    fontVariant: ["tabular-nums"],
  },
  sub: {
    color: colors.textSecondary,
    fontSize: 12,
  },
  headline: {
    fontSize: 14,
    fontWeight: "700",
    lineHeight: 20,
  },
});
