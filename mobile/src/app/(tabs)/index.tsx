import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { router } from "expo-router";
import { useEffect, useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { CheckInCountdown } from "../../components/CheckInCountdown";
import { JourneyStatusBadge } from "../../components/JourneyStatusBadge";
import { LocationSharingPanel } from "../../components/LocationSharingPanel";
import { RiskIndicatorCard } from "../../components/RiskIndicatorCard";
import { SosConfirmModal } from "../../components/SosConfirmModal";
import { useAuth } from "../../context/AuthContext";
import { useMobileLocationSharing } from "../../hooks/useMobileLocationSharing";
import { ApiError } from "../../services/apiClient";
import {
  cancelJourney,
  confirmCheckIn,
  generateIdempotencyKey,
  listJourneys,
  markSafeArrival,
  simulateLocalDeadline,
  simulateLocalEscalation,
  triggerSos,
  updateLocationConsent,
} from "../../services/journeyService";
import { syncLocalCheckInReminder } from "../../services/pushNotifications";
import { colors, radii, spacing } from "../../theme/tokens";

export default function ActiveDashboardScreen() {
  const { session, authMode } = useAuth();
  const queryClient = useQueryClient();
  const token = session?.idToken ?? "";
  const [actionIdemKey, setActionIdemKey] = useState(generateIdempotencyKey);
  const [sosModalVisible, setSosModalVisible] = useState(false);
  const [sosIdemKey, setSosIdemKey] = useState(generateIdempotencyKey);

  const journeysQuery = useQuery({
    queryKey: ["journeys", session?.userId],
    queryFn: () => listJourneys(token),
    enabled: Boolean(token),
    refetchInterval: (query) => {
      const items = query.state.data?.items ?? [];
      const hasActive = items.some(
        (j) => j.status === "ACTIVE" || j.status === "OVERDUE" || j.status === "ESCALATING",
      );
      return hasActive ? 15_000 : false;
    },
  });

  const journeys = journeysQuery.data?.items ?? [];
  const activeJourney = journeys.find(
    (j) => j.status === "ACTIVE" || j.status === "OVERDUE" || j.status === "ESCALATING",
  );

  useEffect(() => {
    void syncLocalCheckInReminder(activeJourney ?? null);
  }, [
    activeJourney,
    activeJourney?.journey_id,
    activeJourney?.status,
    activeJourney?.current_checkin?.checkin_id,
    activeJourney?.current_checkin?.status,
  ]);

  const invalidateAll = () => {
    void queryClient.invalidateQueries({ queryKey: ["journeys", session?.userId] });
    void queryClient.invalidateQueries({ queryKey: ["me", session?.userId] });
    if (activeJourney) {
      void queryClient.invalidateQueries({ queryKey: ["journey", activeJourney.journey_id] });
      void queryClient.invalidateQueries({ queryKey: ["journey-events", activeJourney.journey_id] });
    }
  };

  const actionMutation = useMutation({
    mutationFn: async (
      action: "checkin" | "safe" | "cancel" | "false-alarm" | "sim-deadline" | "sim-escalation",
    ) => {
      if (!activeJourney) throw new Error("No active journey.");
      if (action === "checkin") {
        return confirmCheckIn(
          token,
          activeJourney.journey_id,
          activeJourney.current_checkin?.checkin_id,
        );
      }
      if (action === "safe") {
        return markSafeArrival(token, activeJourney.journey_id, actionIdemKey);
      }
      if (action === "false-alarm") {
        return cancelJourney(
          token,
          activeJourney.journey_id,
          "False alarm - traveller confirmed safe",
          actionIdemKey,
        );
      }
      if (action === "sim-deadline") {
        return simulateLocalDeadline(token, activeJourney.journey_id);
      }
      if (action === "sim-escalation") {
        return simulateLocalEscalation(token, activeJourney.journey_id);
      }
      return cancelJourney(token, activeJourney.journey_id, undefined, actionIdemKey);
    },
    onSuccess: () => {
      setActionIdemKey(generateIdempotencyKey());
      invalidateAll();
    },
    onError: (err) => {
      if (err instanceof ApiError && err.status === 409) {
        // State may have changed from the Web app; immediately sync latest server state.
        invalidateAll();
      }
    },
  });

  const sosMutation = useMutation({
    mutationFn: (note: string) => {
      if (!activeJourney) throw new Error("No active journey.");
      return triggerSos(
        token,
        activeJourney.journey_id,
        { confirmed: true, note: note || undefined },
        sosIdemKey,
      );
    },
    onSuccess: () => {
      setSosModalVisible(false);
      setSosIdemKey(generateIdempotencyKey());
      invalidateAll();
    },
  });

  const consentMutation = useMutation({
    mutationFn: (enabled: boolean) => {
      if (!activeJourney) throw new Error("No active journey.");
      return updateLocationConsent(token, activeJourney.journey_id, enabled);
    },
    onSuccess: () => {
      invalidateAll();
    },
  });

  const isNonTerminal =
    activeJourney?.status === "ACTIVE" ||
    activeJourney?.status === "OVERDUE" ||
    activeJourney?.status === "ESCALATING";

  const locationState = useMobileLocationSharing({
    token,
    journeyId: activeJourney?.journey_id ?? "",
    consentEnabled: Boolean(activeJourney?.location_sharing_enabled),
    isActive: Boolean(isNonTerminal),
    shareExpiresAt: activeJourney?.share_expires_at ?? null,
    onUploaded: invalidateAll,
    onJourneyOutOfSync: invalidateAll,
  });

  if (journeysQuery.isLoading) {
    return (
      <View style={styles.center}>
        <ActivityIndicator size="large" color={colors.accent} />
        <Text style={styles.muted}>Syncing journey status...</Text>
      </View>
    );
  }

  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={styles.container}
      refreshControl={
        <RefreshControl
          refreshing={journeysQuery.isRefetching}
          onRefresh={() => void journeysQuery.refetch()}
          tintColor={colors.accent}
        />
      }
    >
      {journeysQuery.isError && (
        <View style={styles.errorBanner}>
          <Text style={styles.danger}>
            {journeysQuery.error instanceof ApiError
              ? journeysQuery.error.message
              : "Could not sync journeys. Pull to refresh."}
          </Text>
        </View>
      )}

      {activeJourney ? (
        <>
          <View style={styles.card}>
            <View style={styles.topRow}>
              <JourneyStatusBadge status={activeJourney.status} />
              <Text style={styles.muted}>
                Location: {activeJourney.location_sharing_enabled ? "Opted In" : "Disabled"}
              </Text>
            </View>

            <Text style={styles.title}>{activeJourney.destination_label}</Text>
            <Text style={styles.muted}>
              Expected arrival: {new Date(activeJourney.expected_arrival_at).toLocaleString()}
            </Text>

            <CheckInCountdown
              dueAtIso={activeJourney.next_checkin_due_at}
              status={activeJourney.status}
              currentCheckIn={activeJourney.current_checkin}
            />

            <View style={styles.actionStack}>
              <Pressable
                style={[styles.primaryButton, actionMutation.isPending && styles.disabled]}
                disabled={actionMutation.isPending}
                onPress={() => actionMutation.mutate("checkin")}
                accessibilityRole="button"
              >
                <Text style={styles.primaryButtonText}>Confirm Check-In</Text>
              </Pressable>

              <View style={styles.rowActions}>
                <Pressable
                  style={[styles.safeButton, actionMutation.isPending && styles.disabled]}
                  disabled={actionMutation.isPending}
                  onPress={() => actionMutation.mutate("safe")}
                  accessibilityRole="button"
                >
                  <Text style={styles.safeButtonText}>Mark Safe Arrival</Text>
                </Pressable>

                <Pressable
                  style={[styles.secondaryButton, actionMutation.isPending && styles.disabled]}
                  disabled={actionMutation.isPending}
                  onPress={() =>
                    actionMutation.mutate(
                      activeJourney.status === "ESCALATING" ? "false-alarm" : "cancel",
                    )
                  }
                  accessibilityRole="button"
                >
                  <Text style={styles.secondaryButtonText}>
                    {activeJourney.status === "ESCALATING" ? "Cancel False Alarm" : "Cancel Journey"}
                  </Text>
                </Pressable>
              </View>

              {(activeJourney.status === "ACTIVE" || activeJourney.status === "OVERDUE") && (
                <Pressable
                  style={[styles.sosButton, actionMutation.isPending && styles.disabled]}
                  disabled={actionMutation.isPending}
                  onPress={() => {
                    setSosIdemKey(generateIdempotencyKey());
                    sosMutation.reset();
                    setSosModalVisible(true);
                  }}
                  accessibilityRole="button"
                >
                  <Text style={styles.sosButtonText}>Trigger SOS</Text>
                </Pressable>
              )}

              {authMode === "mock" && activeJourney.status === "ACTIVE" && (
                <Pressable
                  style={styles.secondaryButton}
                  disabled={actionMutation.isPending}
                  onPress={() => actionMutation.mutate("sim-deadline")}
                >
                  <Text style={styles.secondaryButtonText}>Simulate Missed Deadline (Demo)</Text>
                </Pressable>
              )}

              {authMode === "mock" &&
                (activeJourney.status === "OVERDUE" || activeJourney.status === "ESCALATING") && (
                  <Pressable
                    style={styles.secondaryButton}
                    disabled={actionMutation.isPending}
                    onPress={() => actionMutation.mutate("sim-escalation")}
                  >
                    <Text style={styles.secondaryButtonText}>
                      Simulate Escalation Step (Demo)
                    </Text>
                  </Pressable>
                )}

              <Pressable
                style={styles.linkButton}
                onPress={() => router.push(`/journey/${activeJourney.journey_id}`)}
              >
                <Text style={styles.linkText}>Open Timeline, Share Links &amp; History &rarr;</Text>
              </Pressable>
            </View>

            {actionMutation.isError && (
              <Text style={styles.danger} accessibilityRole="alert">
                {actionMutation.error instanceof ApiError
                  ? actionMutation.error.message
                  : "Journey action failed."}
              </Text>
            )}
          </View>

          <RiskIndicatorCard journey={activeJourney} />

          <LocationSharingPanel
            consentEnabled={activeJourney.location_sharing_enabled}
            isNonTerminal={Boolean(isNonTerminal)}
            isUpdatingConsent={consentMutation.isPending}
            consentError={
              consentMutation.isError
                ? consentMutation.error instanceof ApiError
                  ? consentMutation.error.message
                  : "Could not update location consent."
                : null
            }
            effectiveMode={locationState.effectiveMode}
            statusMessage={locationState.statusMessage}
            lastReading={locationState.lastReading}
            freshness={locationState.freshness}
            onToggleConsent={(enabled) => consentMutation.mutate(enabled)}
            onShareOnce={() => void locationState.shareOnce()}
            onStartForeground={() => void locationState.startContinuous({ background: false })}
            onStartBackground={() => void locationState.startContinuous({ background: true })}
            onStopTracking={() => void locationState.stopContinuous()}
          />

          <SosConfirmModal
            visible={sosModalVisible}
            isSubmitting={sosMutation.isPending}
            errorMessage={
              sosMutation.isError
                ? sosMutation.error instanceof ApiError
                  ? sosMutation.error.message
                  : "Failed to trigger SOS."
                : null
            }
            destinationLabel={activeJourney.destination_label}
            contactCount={activeJourney.contact_ids.length}
            onConfirm={(note) => sosMutation.mutate(note)}
            onClose={() => setSosModalVisible(false)}
          />
        </>
      ) : (
        <View style={styles.card}>
          <Text style={styles.title}>No Active Journey</Text>
          <Text style={styles.muted}>
            Start a monitored journey whenever you travel alone so NightShield can track your
            scheduled check-ins across Android and Web.
          </Text>
          <Pressable
            style={styles.primaryButton}
            onPress={() => router.push("/(tabs)/journeys")}
            accessibilityRole="button"
          >
            <Text style={styles.primaryButtonText}>Create New Journey</Text>
          </Pressable>
        </View>
      )}

      <View style={styles.card}>
        <Text style={styles.sectionTitle}>Important Safety Limitations</Text>
        <Text style={styles.muted}>
          NightShield notifies designated verified contacts only and does not replace local
          emergency numbers (e.g., 112 or 911).
        </Text>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bgPrimary },
  container: { padding: spacing.md, gap: spacing.md },
  center: {
    flex: 1,
    backgroundColor: colors.bgPrimary,
    alignItems: "center",
    justifyContent: "center",
    gap: spacing.sm,
  },
  card: {
    backgroundColor: colors.bgSurface,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.md,
    padding: spacing.md,
    gap: spacing.sm,
  },
  topRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    flexWrap: "wrap",
    gap: spacing.xs,
  },
  title: { color: colors.textPrimary, fontSize: 22, fontWeight: "700" },
  sectionTitle: { color: colors.textPrimary, fontSize: 16, fontWeight: "700" },
  muted: { color: colors.textSecondary, fontSize: 14, lineHeight: 20 },
  danger: { color: colors.danger, fontSize: 14 },
  errorBanner: {
    backgroundColor: "rgba(248, 113, 113, 0.12)",
    borderColor: colors.danger,
    borderWidth: 1,
    borderRadius: radii.sm,
    padding: spacing.sm,
  },
  actionStack: { gap: spacing.sm, marginTop: spacing.xs },
  rowActions: { flexDirection: "row", gap: spacing.sm },
  primaryButton: {
    backgroundColor: colors.accentStrong,
    borderColor: colors.accent,
    borderWidth: 1,
    borderRadius: radii.sm,
    minHeight: 48,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: 14,
  },
  primaryButtonText: { color: colors.textPrimary, fontSize: 16, fontWeight: "700" },
  safeButton: {
    flex: 1,
    backgroundColor: colors.safe,
    borderRadius: radii.sm,
    minHeight: 48,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: 10,
  },
  safeButtonText: { color: colors.safeText, fontSize: 14, fontWeight: "700" },
  secondaryButton: {
    flex: 1,
    backgroundColor: colors.bgElevated,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.sm,
    minHeight: 48,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: 10,
  },
  secondaryButtonText: { color: colors.textPrimary, fontSize: 14, fontWeight: "600" },
  sosButton: {
    backgroundColor: colors.dangerStrong,
    borderColor: colors.danger,
    borderWidth: 1,
    borderRadius: radii.sm,
    minHeight: 50,
    alignItems: "center",
    justifyContent: "center",
  },
  sosButtonText: { color: colors.textPrimary, fontSize: 16, fontWeight: "800" },
  linkButton: { paddingVertical: 6 },
  linkText: { color: colors.accent, fontSize: 14, fontWeight: "600" },
  disabled: { opacity: 0.6 },
});
