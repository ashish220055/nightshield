import { StyleSheet, Text, View } from "react-native";
import { evaluateJourneyRisk, type RiskLevel } from "../domain/riskIndicators";
import { colors, radii, spacing } from "../theme/tokens";
import type { Journey } from "../types/api";

interface RiskIndicatorCardProps {
  journey: Journey;
  isLocationStale?: boolean;
}

const LEVEL_COLORS: Record<RiskLevel, { bg: string; text: string }> = {
  LOW: { bg: colors.safe, text: colors.safeText },
  ELEVATED: { bg: colors.warn, text: colors.warnText },
  HIGH: { bg: colors.danger, text: colors.dangerText },
};

export function RiskIndicatorCard({ journey, isLocationStale = false }: RiskIndicatorCardProps) {
  const risk = evaluateJourneyRisk(journey, { isLocationStale });
  const pill = LEVEL_COLORS[risk.level];

  return (
    <View style={styles.card}>
      <View style={styles.header}>
        <Text style={styles.title}>Rule-Based Risk Status</Text>
        <View style={[styles.badge, { backgroundColor: pill.bg }]}>
          <Text style={[styles.badgeText, { color: pill.text }]}>{risk.level}</Text>
        </View>
      </View>
      <Text style={styles.headline}>{risk.headline}</Text>
      {risk.reasons.map((reason) => (
        <Text key={reason} style={styles.reason}>
          &bull; {reason}
        </Text>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: colors.bgSurface,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.md,
    padding: spacing.md,
    gap: 6,
  },
  header: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: spacing.sm,
  },
  title: {
    color: colors.textPrimary,
    fontSize: 16,
    fontWeight: "700",
  },
  badge: {
    paddingHorizontal: 10,
    paddingVertical: 3,
    borderRadius: radii.full,
  },
  badgeText: {
    fontSize: 12,
    fontWeight: "700",
  },
  headline: {
    color: colors.textPrimary,
    fontSize: 14,
    fontWeight: "600",
  },
  reason: {
    color: colors.textSecondary,
    fontSize: 13,
    lineHeight: 19,
  },
});
