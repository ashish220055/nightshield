import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocalSearchParams } from "expo-router";
import { useState } from "react";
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
import { TemporarySharePanel } from "../../components/TemporarySharePanel";
import { useAuth } from "../../context/AuthContext";
import { useMobileLocationSharing } from "../../hooks/useMobileLocationSharing";
import { ApiError } from "../../services/apiClient";
import {
  cancelJourney,
  confirmCheckIn,
  fetchMockNotifications,
  generateIdempotencyKey,
  getJourney,
  listJourneyEvents,
  listJourneyNotifications,
  markSafeArrival,
  startJourney,
  triggerSos,
  updateLocationConsent,
} from "../../services/journeyService";
import { colors, radii, spacing } from "../../theme/tokens";

export default function JourneyDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const journeyId = typeof id === "string" ? id : "";
  const { session, authMode } = useAuth();
  const queryClient = useQueryClient();
  const token = session?.idToken ?? "";
  const [sosModalVisible, setSosModalVisible] = useState(false);
  const [sosIdemKey, setSosIdemKey] = useState(generateIdempotencyKey);

  const journeyQuery = useQuery({
    queryKey: ["journey", journeyId],
    queryFn: () => getJourney(token, journeyId),
    enabled: Boolean(token && journeyId),
  });

  const eventsQuery = useQuery({
    queryKey: ["journey-events", journeyId],
    queryFn: () => listJourneyEvents(token, journeyId),
    enabled: Boolean(token && journeyId),
  });

  const notificationsQuery = useQuery({
    queryKey: ["journey-notifications", journeyId],
    queryFn: () => listJourneyNotifications(token, journeyId),
    enabled: Boolean(token && journeyId),
  });

  const mockMessagesQuery = useQuery({
    queryKey: ["mock-notifications", journeyId],
    queryFn: fetchMockNotifications,
    enabled: authMode === "mock" && Boolean(token && journeyId),
  });

  const actionMutation = useMutation({
    mutationFn: (action: "start" | "checkin" | "safe" | "cancel" | "false-alarm") => {
      if (action === "start") return startJourney(token, journeyId);
      if (action === "checkin") {
        return confirmCheckIn(token, journeyId, journeyQuery.data?.current_checkin?.checkin_id);
      }
      if (action === "safe") return markSafeArrival(token, journeyId);
      if (action === "false-alarm") {
        return cancelJourney(token, journeyId, "False alarm - traveller confirmed safe");
      }
      return cancelJourney(token, journeyId);
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["journey", journeyId] });
      void queryClient.invalidateQueries({ queryKey: ["journey-events", journeyId] });
      void queryClient.invalidateQueries({ queryKey: ["journey-notifications", journeyId] });
      void queryClient.invalidateQueries({ queryKey: ["mock-notifications", journeyId] });
      void queryClient.invalidateQueries({ queryKey: ["journeys", session?.userId] });
    },
  });

  const sosMutation = useMutation({
    mutationFn: (note: string) =>
      triggerSos(token, journeyId, { confirmed: true, note: note || undefined }, sosIdemKey),
    onSuccess: () => {
      setSosModalVisible(false);
      setSosIdemKey(generateIdempotencyKey());
      void queryClient.invalidateQueries({ queryKey: ["journey", journeyId] });
      void queryClient.invalidateQueries({ queryKey: ["journey-events", journeyId] });
      void queryClient.invalidateQueries({ queryKey: ["journey-notifications", journeyId] });
      void queryClient.invalidateQueries({ queryKey: ["mock-notifications", journeyId] });
      void queryClient.invalidateQueries({ queryKey: ["journeys", session?.userId] });
    },
  });

  const journey = journeyQuery.data;
  const events = eventsQuery.data?.items ?? [];
  const notifications = notificationsQuery.data?.items ?? [];
  const mockMessages = (mockMessagesQuery.data?.items ?? []).filter(
    (msg) => msg.journey_id === journeyId,
  );
  const isNonTerminal =
    journey?.status === "ACTIVE" ||
    journey?.status === "OVERDUE" ||
    journey?.status === "ESCALATING";
  const isActiveOrDraft = isNonTerminal || journey?.status === "DRAFT";

  const consentMutation = useMutation({
    mutationFn: (enabled: boolean) => updateLocationConsent(token, journeyId, enabled),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["journey", journeyId] });
      void queryClient.invalidateQueries({ queryKey: ["journey-events", journeyId] });
      void queryClient.invalidateQueries({ queryKey: ["journeys", session?.userId] });
    },
  });

  const invalidateDetail = () => {
    void queryClient.invalidateQueries({ queryKey: ["journey", journeyId] });
    void queryClient.invalidateQueries({ queryKey: ["journey-events", journeyId] });
    void queryClient.invalidateQueries({ queryKey: ["journeys", session?.userId] });
  };

  const locationState = useMobileLocationSharing({
    token,
    journeyId,
    consentEnabled: Boolean(journey?.location_sharing_enabled),
    isActive: Boolean(isNonTerminal),
    shareExpiresAt: journey?.share_expires_at ?? null,
    onUploaded: invalidateDetail,
    onJourneyOutOfSync: invalidateDetail,
  });

  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={styles.container}
      refreshControl={
        <RefreshControl
          refreshing={journeyQuery.isRefetching}
          onRefresh={() => {
            void journeyQuery.refetch();
            void eventsQuery.refetch();
            void notificationsQuery.refetch();
          }}
          tintColor={colors.accent}
        />
      }
    >
      {journeyQuery.isLoading && <ActivityIndicator color={colors.accent} />}

      {journeyQuery.isError && (
        <View style={styles.card}>
          <Text style={styles.danger}>
            {journeyQuery.error instanceof ApiError
              ? journeyQuery.error.message
              : "Failed to load journey."}
          </Text>
        </View>
      )}

      {journey && (
        <>
          <View style={styles.card}>
            <JourneyStatusBadge status={journey.status} />
            <Text style={styles.title}>{journey.destination_label}</Text>
            <Text style={styles.muted}>
              Version {journey.version} &middot; Contacts: {journey.contact_ids.length}
            </Text>

            {isNonTerminal && (
              <CheckInCountdown
                dueAtIso={journey.next_checkin_due_at}
                status={journey.status}
                currentCheckIn={journey.current_checkin}
              />
            )}

            <View style={styles.actions}>
              {journey.status === "DRAFT" && (
                <Pressable
                  style={styles.primaryButton}
                  disabled={actionMutation.isPending}
                  onPress={() => actionMutation.mutate("start")}
                >
                  <Text style={styles.primaryButtonText}>Start Journey</Text>
                </Pressable>
              )}
              {isNonTerminal && (
                <>
                  <Pressable
                    style={styles.primaryButton}
                    disabled={actionMutation.isPending}
                    onPress={() => actionMutation.mutate("checkin")}
                  >
                    <Text style={styles.primaryButtonText}>Confirm Check-In</Text>
                  </Pressable>
                  <Pressable
                    style={styles.secondaryButton}
                    disabled={actionMutation.isPending}
                    onPress={() => actionMutation.mutate("safe")}
                  >
                    <Text style={styles.secondaryButtonText}>Mark Safe Arrival</Text>
                  </Pressable>
                </>
              )}
              {(journey.status === "DRAFT" || isNonTerminal) && (
                <Pressable
                  style={styles.secondaryButton}
                  disabled={actionMutation.isPending}
                  onPress={() =>
                    actionMutation.mutate(
                      journey.status === "ESCALATING" ? "false-alarm" : "cancel",
                    )
                  }
                >
                  <Text style={styles.secondaryButtonText}>
                    {journey.status === "ESCALATING" ? "Cancel False Alarm" : "Cancel"}
                  </Text>
                </Pressable>
              )}
              {(journey.status === "ACTIVE" || journey.status === "OVERDUE") && (
                <Pressable
                  style={styles.sosButton}
                  disabled={actionMutation.isPending}
                  onPress={() => {
                    setSosIdemKey(generateIdempotencyKey());
                    sosMutation.reset();
                    setSosModalVisible(true);
                  }}
                >
                  <Text style={styles.sosButtonText}>Trigger SOS</Text>
                </Pressable>
              )}
            </View>
          </View>

          <RiskIndicatorCard journey={journey} />

          <LocationSharingPanel
            consentEnabled={journey.location_sharing_enabled}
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

          <TemporarySharePanel
            token={token}
            journeyId={journey.journey_id}
            isActiveOrDraft={Boolean(isActiveOrDraft)}
            consentEnabled={journey.location_sharing_enabled}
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
            destinationLabel={journey.destination_label}
            contactCount={journey.contact_ids.length}
            onConfirm={(note) => sosMutation.mutate(note)}
            onClose={() => setSosModalVisible(false)}
          />
        </>
      )}

      <View style={styles.card}>
        <Text style={styles.sectionTitle}>Journey Timeline ({events.length})</Text>
        {events.length === 0 ? (
          <Text style={styles.muted}>No timeline events recorded.</Text>
        ) : (
          events.map((evt) => (
            <View key={evt.event_id} style={styles.listItem}>
              <Text style={styles.itemTitle}>{evt.event_type}</Text>
              <Text style={styles.muted}>
                {evt.summary} ({evt.occurred_at})
              </Text>
            </View>
          ))
        )}
      </View>

      <View style={styles.card}>
        <Text style={styles.sectionTitle}>
          Contact Notification History ({notifications.length})
        </Text>
        {notifications.length === 0 ? (
          <Text style={styles.muted}>No escalation or alert notifications queued yet.</Text>
        ) : (
          notifications.map((item) => (
            <View key={item.notification_id} style={styles.listItem}>
              <Text style={styles.itemTitle}>
                {item.status} · {item.template_key} ({item.channel}, attempts: {item.attempt_count})
              </Text>
              {item.last_error_code && <Text style={styles.danger}>{item.last_error_code}</Text>}
            </View>
          ))
        )}
        {authMode === "mock" && mockMessages.length > 0 && (
          <View style={styles.demoBox}>
            <Text style={styles.itemTitle}>Demo Mode Rendered Messages (No Real SMS Sent)</Text>
            {mockMessages.map((msg) => (
              <Text key={msg.notification_id} style={styles.muted}>
                [{msg.channel}] {msg.message_text}
              </Text>
            ))}
          </View>
        )}
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bgPrimary },
  container: { padding: spacing.md, gap: spacing.md },
  card: {
    backgroundColor: colors.bgSurface,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.md,
    padding: spacing.md,
    gap: spacing.sm,
  },
  title: { color: colors.textPrimary, fontSize: 21, fontWeight: "700" },
  sectionTitle: { color: colors.textPrimary, fontSize: 17, fontWeight: "700" },
  muted: { color: colors.textSecondary, fontSize: 13, lineHeight: 19 },
  danger: { color: colors.danger, fontSize: 13 },
  actions: { flexDirection: "row", flexWrap: "wrap", gap: 8, marginTop: 4 },
  primaryButton: {
    backgroundColor: colors.accentStrong,
    borderColor: colors.accent,
    borderWidth: 1,
    borderRadius: radii.sm,
    paddingHorizontal: 14,
    minHeight: 44,
    alignItems: "center",
    justifyContent: "center",
  },
  primaryButtonText: { color: colors.textPrimary, fontWeight: "700", fontSize: 14 },
  secondaryButton: {
    backgroundColor: colors.bgElevated,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.sm,
    paddingHorizontal: 14,
    minHeight: 44,
    alignItems: "center",
    justifyContent: "center",
  },
  secondaryButtonText: { color: colors.textPrimary, fontWeight: "600", fontSize: 14 },
  sosButton: {
    backgroundColor: colors.dangerStrong,
    borderColor: colors.danger,
    borderWidth: 1,
    borderRadius: radii.sm,
    paddingHorizontal: 14,
    minHeight: 44,
    alignItems: "center",
    justifyContent: "center",
  },
  sosButtonText: { color: colors.textPrimary, fontWeight: "800", fontSize: 14 },
  listItem: {
    borderTopColor: colors.border,
    borderTopWidth: 1,
    paddingTop: 8,
    gap: 2,
  },
  itemTitle: { color: colors.textPrimary, fontSize: 14, fontWeight: "700" },
  demoBox: {
    backgroundColor: colors.bgPrimary,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.sm,
    padding: spacing.sm,
    gap: 4,
  },
});
