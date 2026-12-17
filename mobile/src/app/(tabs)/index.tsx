import { useQuery } from "@tanstack/react-query";
import { ScrollView, StyleSheet, Text, View } from "react-native";
import { getApiBaseUrl, getAuthConfig } from "../../config/env";
import { fetchReadiness } from "../../services/healthService";
import { colors, radii, spacing } from "../../theme/tokens";

export default function ActiveDashboardScreen() {
  const authConfig = getAuthConfig();
  const healthQuery = useQuery({
    queryKey: ["health-ready"],
    queryFn: fetchReadiness,
  });

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.container}>
      <View style={styles.card}>
        <Text style={styles.badge}>Android App Foundation</Text>
        <Text style={styles.title}>NightShield Personal Safety</Text>
        <Text style={styles.muted}>
          Shared backend connectivity configured for {getApiBaseUrl()} ({authConfig.mode} mode).
        </Text>
      </View>

      <View style={styles.card}>
        <Text style={styles.sectionTitle}>Backend Readiness</Text>
        {healthQuery.isLoading ? (
          <Text style={styles.muted}>Checking shared NightShield API...</Text>
        ) : healthQuery.isError ? (
          <Text style={styles.danger}>
            Backend unreachable right now. Start local server or run adb reverse tcp:8000
            tcp:8000.
          </Text>
        ) : (
          <Text style={styles.safe}>
            API {healthQuery.data?.status.toUpperCase()} ({healthQuery.data?.service})
          </Text>
        )}
      </View>

      <View style={styles.card}>
        <Text style={styles.sectionTitle}>Safety Boundaries</Text>
        <Text style={styles.muted}>
          NightShield notifies designated verified trusted contacts only and does not replace local
          emergency services (112 / 911).
        </Text>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
    backgroundColor: colors.bgPrimary,
  },
  container: {
    padding: spacing.md,
    gap: spacing.md,
  },
  card: {
    backgroundColor: colors.bgSurface,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.md,
    padding: spacing.md,
    gap: spacing.xs,
  },
  badge: {
    alignSelf: "flex-start",
    backgroundColor: colors.safe,
    color: colors.safeText,
    fontWeight: "700",
    fontSize: 12,
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: radii.full,
    overflow: "hidden",
  },
  title: {
    color: colors.textPrimary,
    fontSize: 22,
    fontWeight: "700",
  },
  sectionTitle: {
    color: colors.textPrimary,
    fontSize: 17,
    fontWeight: "700",
  },
  muted: {
    color: colors.textSecondary,
    fontSize: 14,
    lineHeight: 20,
  },
  safe: {
    color: colors.safe,
    fontSize: 14,
    fontWeight: "600",
  },
  danger: {
    color: colors.danger,
    fontSize: 14,
  },
});
