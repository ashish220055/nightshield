import { StyleSheet, Text, View } from "react-native";
import type { JourneyStatus } from "../types/api";
import { colors, radii } from "../theme/tokens";

interface JourneyStatusBadgeProps {
  status: JourneyStatus;
}

const STATUS_STYLE_MAP: Record<
  JourneyStatus,
  { bg: string; text: string; label: string }
> = {
  ACTIVE: { bg: colors.safe, text: colors.safeText, label: "ACTIVE" },
  SAFE: { bg: colors.safe, text: colors.safeText, label: "SAFE" },
  OVERDUE: { bg: colors.warn, text: colors.warnText, label: "OVERDUE" },
  DRAFT: { bg: colors.bgElevated, text: colors.textSecondary, label: "DRAFT" },
  ESCALATING: { bg: colors.danger, text: colors.dangerText, label: "ESCALATING" },
  CANCELLED: { bg: colors.bgElevated, text: colors.textSecondary, label: "CANCELLED" },
  EXPIRED: { bg: colors.bgElevated, text: colors.textSecondary, label: "EXPIRED" },
};

export function JourneyStatusBadge({ status }: JourneyStatusBadgeProps) {
  const styleCfg = STATUS_STYLE_MAP[status];
  return (
    <View style={[styles.badge, { backgroundColor: styleCfg.bg }]}>
      <Text style={[styles.text, { color: styleCfg.text }]}>{styleCfg.label}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  badge: {
    alignSelf: "flex-start",
    paddingHorizontal: 11,
    paddingVertical: 4,
    borderRadius: radii.full,
  },
  text: {
    fontSize: 12,
    fontWeight: "700",
    letterSpacing: 0.4,
  },
});
