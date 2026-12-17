import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { router } from "expo-router";
import { useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  TextInput,
  View,
} from "react-native";
import { JourneyStatusBadge } from "../../components/JourneyStatusBadge";
import { useAuth } from "../../context/AuthContext";
import { ApiError } from "../../services/apiClient";
import { listContacts } from "../../services/contactService";
import {
  createJourney,
  generateIdempotencyKey,
  listJourneys,
  startJourney,
} from "../../services/journeyService";
import { colors, radii, spacing } from "../../theme/tokens";

const ARRIVAL_OFFSET_MINUTES = [30, 60, 90, 120] as const;
const INTERVAL_MINUTES = [5, 15, 30] as const;
const GRACE_MINUTES = [2, 3, 5] as const;

export default function JourneysScreen() {
  const { session } = useAuth();
  const queryClient = useQueryClient();
  const token = session?.idToken ?? "";

  const [originLabel, setOriginLabel] = useState("");
  const [destinationLabel, setDestinationLabel] = useState("");
  const [arrivalMinutes, setArrivalMinutes] = useState<number>(60);
  const [intervalMinutes, setIntervalMinutes] = useState<number>(15);
  const [graceMinutes, setGraceMinutes] = useState<number>(3);
  const [selectedContactIds, setSelectedContactIds] = useState<string[]>([]);
  const [startImmediately, setStartImmediately] = useState(true);
  const [locationConsent, setLocationConsent] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [submitIdemKey, setSubmitIdemKey] = useState(generateIdempotencyKey);

  const journeysQuery = useQuery({
    queryKey: ["journeys", session?.userId],
    queryFn: () => listJourneys(token),
    enabled: Boolean(token),
  });

  const contactsQuery = useQuery({
    queryKey: ["contacts", session?.userId],
    queryFn: () => listContacts(token),
    enabled: Boolean(token),
  });

  const verifiedContacts = (contactsQuery.data?.items ?? []).filter(
    (c) => c.verification_status === "VERIFIED",
  );
  const journeys = journeysQuery.data?.items ?? [];
  const activeJourney = journeys.find(
    (j) => j.status === "ACTIVE" || j.status === "OVERDUE" || j.status === "ESCALATING",
  );

  const invalidateAll = () => {
    void queryClient.invalidateQueries({ queryKey: ["journeys", session?.userId] });
    void queryClient.invalidateQueries({ queryKey: ["me", session?.userId] });
  };

  const createMutation = useMutation({
    mutationFn: () => {
      const expectedIso = new Date(Date.now() + arrivalMinutes * 60_000).toISOString();
      return createJourney(
        token,
        {
          origin_label: originLabel.trim() || null,
          destination_label: destinationLabel.trim(),
          expected_arrival_at: expectedIso,
          checkin_interval_seconds: intervalMinutes * 60,
          grace_period_seconds: graceMinutes * 60,
          contact_ids: selectedContactIds,
          location_sharing_enabled: locationConsent,
          start_immediately: startImmediately,
        },
        submitIdemKey,
      );
    },
    onSuccess: (created) => {
      setOriginLabel("");
      setDestinationLabel("");
      setSelectedContactIds([]);
      setLocationConsent(false);
      setFormError(null);
      setSubmitIdemKey(generateIdempotencyKey());
      invalidateAll();
      if (created.status === "ACTIVE") {
        router.replace("/(tabs)");
      }
    },
    onError: (err) => {
      setFormError(err instanceof Error ? err.message : "Failed to create journey.");
    },
  });

  const startDraftMutation = useMutation({
    mutationFn: (journeyId: string) => startJourney(token, journeyId),
    onSuccess: () => {
      invalidateAll();
      router.replace("/(tabs)");
    },
  });

  function toggleContact(contactId: string) {
    setSubmitIdemKey(generateIdempotencyKey());
    setSelectedContactIds((prev) =>
      prev.includes(contactId) ? prev.filter((id) => id !== contactId) : [...prev, contactId],
    );
  }

  function handleCreate() {
    if (!destinationLabel.trim()) {
      setFormError("Destination label is required.");
      return;
    }
    if (selectedContactIds.length === 0) {
      setFormError("Select at least one verified trusted contact.");
      return;
    }
    setFormError(null);
    createMutation.mutate();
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
      <View style={styles.card}>
        <Text style={styles.title}>Create Journey</Text>

        {contactsQuery.isLoading ? (
          <ActivityIndicator color={colors.accent} />
        ) : verifiedContacts.length === 0 ? (
          <View style={styles.emptyBox}>
            <Text style={styles.muted}>
              Add and verify at least one trusted contact before creating a journey.
            </Text>
            <Pressable
              style={styles.secondaryButton}
              onPress={() => router.push("/(tabs)/contacts")}
            >
              <Text style={styles.secondaryButtonText}>Go to Contacts</Text>
            </Pressable>
          </View>
        ) : (
          <>
            <View style={styles.field}>
              <Text style={styles.label}>Origin (optional)</Text>
              <TextInput
                style={styles.input}
                value={originLabel}
                onChangeText={(text) => {
                  setOriginLabel(text);
                  setSubmitIdemKey(generateIdempotencyKey());
                }}
                placeholder="Office / Campus"
                placeholderTextColor={colors.textSecondary}
              />
            </View>

            <View style={styles.field}>
              <Text style={styles.label}>Destination</Text>
              <TextInput
                style={styles.input}
                value={destinationLabel}
                onChangeText={(text) => {
                  setDestinationLabel(text);
                  setSubmitIdemKey(generateIdempotencyKey());
                }}
                placeholder="Home - Indiranagar"
                placeholderTextColor={colors.textSecondary}
              />
            </View>

            <View style={styles.field}>
              <Text style={styles.label}>Expected arrival in</Text>
              <View style={styles.chipRow}>
                {ARRIVAL_OFFSET_MINUTES.map((mins) => (
                  <Pressable
                    key={mins}
                    style={[styles.chip, arrivalMinutes === mins && styles.chipSelected]}
                    onPress={() => {
                      setArrivalMinutes(mins);
                      setSubmitIdemKey(generateIdempotencyKey());
                    }}
                  >
                    <Text style={styles.chipText}>{mins}m</Text>
                  </Pressable>
                ))}
              </View>
            </View>

            <View style={styles.field}>
              <Text style={styles.label}>Check-in interval</Text>
              <View style={styles.chipRow}>
                {INTERVAL_MINUTES.map((mins) => (
                  <Pressable
                    key={mins}
                    style={[styles.chip, intervalMinutes === mins && styles.chipSelected]}
                    onPress={() => {
                      setIntervalMinutes(mins);
                      setSubmitIdemKey(generateIdempotencyKey());
                    }}
                  >
                    <Text style={styles.chipText}>{mins}m</Text>
                  </Pressable>
                ))}
              </View>
            </View>

            <View style={styles.field}>
              <Text style={styles.label}>Grace window</Text>
              <View style={styles.chipRow}>
                {GRACE_MINUTES.map((mins) => (
                  <Pressable
                    key={mins}
                    style={[styles.chip, graceMinutes === mins && styles.chipSelected]}
                    onPress={() => {
                      setGraceMinutes(mins);
                      setSubmitIdemKey(generateIdempotencyKey());
                    }}
                  >
                    <Text style={styles.chipText}>{mins}m</Text>
                  </Pressable>
                ))}
              </View>
            </View>

            <View style={styles.field}>
              <Text style={styles.label}>Verified Trusted Contacts</Text>
              <View style={styles.chipRow}>
                {verifiedContacts.map((contact) => {
                  const selected = selectedContactIds.includes(contact.contact_id);
                  return (
                    <Pressable
                      key={contact.contact_id}
                      style={[styles.chip, selected && styles.chipSelected]}
                      onPress={() => toggleContact(contact.contact_id)}
                    >
                      <Text style={styles.chipText}>
                        {selected ? "✓ " : ""}
                        {contact.name}
                      </Text>
                    </Pressable>
                  );
                })}
              </View>
            </View>

            <View style={styles.switchRow}>
              <Text style={styles.label}>Start journey immediately</Text>
              <Switch
                value={startImmediately}
                onValueChange={(val) => {
                  setStartImmediately(val);
                  setSubmitIdemKey(generateIdempotencyKey());
                }}
              />
            </View>

            <View style={styles.switchBox}>
              <View style={styles.switchRow}>
                <Text style={styles.label}>Allow optional live location sharing</Text>
                <Switch
                  value={locationConsent}
                  onValueChange={(val) => {
                    setLocationConsent(val);
                    setSubmitIdemKey(generateIdempotencyKey());
                  }}
                />
              </View>
              <Text style={styles.muted}>
                Opt-in only. Points expire after 24 hours and can be disabled anytime.
              </Text>
            </View>

            {formError && (
              <Text style={styles.danger} accessibilityRole="alert">
                {formError}
              </Text>
            )}

            <Pressable
              style={[
                styles.primaryButton,
                (createMutation.isPending || (Boolean(activeJourney) && startImmediately)) &&
                  styles.disabled,
              ]}
              disabled={createMutation.isPending || (Boolean(activeJourney) && startImmediately)}
              onPress={handleCreate}
              accessibilityRole="button"
            >
              <Text style={styles.primaryButtonText}>
                {createMutation.isPending ? "Creating..." : "Create Journey"}
              </Text>
            </Pressable>

            {activeJourney && startImmediately && (
              <Text style={styles.muted}>
                Finish or cancel your active journey before starting another, or turn off
                &quot;Start immediately&quot; to save a draft.
              </Text>
            )}
          </>
        )}
      </View>

      <View style={styles.card}>
        <Text style={styles.title}>Journey History ({journeys.length})</Text>

        {journeysQuery.isLoading && <ActivityIndicator color={colors.accent} />}

        {!journeysQuery.isLoading && journeys.length === 0 && (
          <Text style={styles.muted}>No journeys created yet.</Text>
        )}

        {journeys.map((journey) => (
          <View key={journey.journey_id} style={styles.historyItem}>
            <View style={styles.historyHeader}>
              <Text style={styles.historyDest}>
                {journey.origin_label ? `${journey.origin_label} -> ` : ""}
                {journey.destination_label}
              </Text>
              <JourneyStatusBadge status={journey.status} />
            </View>
            <Text style={styles.muted}>
              Arrival: {new Date(journey.expected_arrival_at).toLocaleString()}
            </Text>
            <View style={styles.historyActions}>
              {journey.status === "DRAFT" && (
                <Pressable
                  style={styles.secondaryButton}
                  disabled={Boolean(activeJourney) || startDraftMutation.isPending}
                  onPress={() => startDraftMutation.mutate(journey.journey_id)}
                >
                  <Text style={styles.secondaryButtonText}>Start Draft</Text>
                </Pressable>
              )}
              <Pressable
                style={styles.secondaryButton}
                onPress={() => router.push(`/journey/${journey.journey_id}`)}
              >
                <Text style={styles.secondaryButtonText}>Timeline &amp; Details</Text>
              </Pressable>
            </View>
          </View>
        ))}

        {startDraftMutation.isError && (
          <Text style={styles.danger}>
            {startDraftMutation.error instanceof ApiError
              ? startDraftMutation.error.message
              : "Could not start draft journey."}
          </Text>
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
  emptyBox: { gap: spacing.sm },
  title: { color: colors.textPrimary, fontSize: 19, fontWeight: "700" },
  field: { gap: 4 },
  label: { color: colors.textPrimary, fontSize: 14, fontWeight: "600", flexShrink: 1 },
  muted: { color: colors.textSecondary, fontSize: 13, lineHeight: 19 },
  danger: { color: colors.danger, fontSize: 14 },
  input: {
    backgroundColor: colors.bgPrimary,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.sm,
    color: colors.textPrimary,
    paddingHorizontal: 12,
    paddingVertical: 10,
    fontSize: 15,
  },
  chipRow: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  chip: {
    backgroundColor: colors.bgPrimary,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.full,
    paddingHorizontal: 12,
    paddingVertical: 8,
  },
  chipSelected: {
    borderColor: colors.accent,
    backgroundColor: "rgba(56, 189, 248, 0.2)",
  },
  chipText: { color: colors.textPrimary, fontSize: 13, fontWeight: "600" },
  switchRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    gap: spacing.sm,
  },
  switchBox: {
    backgroundColor: colors.bgPrimary,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.sm,
    padding: spacing.sm,
    gap: 4,
  },
  primaryButton: {
    backgroundColor: colors.accentStrong,
    borderColor: colors.accent,
    borderWidth: 1,
    borderRadius: radii.sm,
    minHeight: 48,
    alignItems: "center",
    justifyContent: "center",
  },
  primaryButtonText: { color: colors.textPrimary, fontSize: 16, fontWeight: "700" },
  secondaryButton: {
    backgroundColor: colors.bgElevated,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.sm,
    paddingHorizontal: 12,
    paddingVertical: 10,
    minHeight: 44,
    alignItems: "center",
    justifyContent: "center",
  },
  secondaryButtonText: { color: colors.textPrimary, fontSize: 13, fontWeight: "600" },
  historyItem: {
    backgroundColor: colors.bgPrimary,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.sm,
    padding: spacing.sm,
    gap: 6,
  },
  historyHeader: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    gap: spacing.xs,
  },
  historyDest: { color: colors.textPrimary, fontSize: 15, fontWeight: "700", flex: 1 },
  historyActions: { flexDirection: "row", flexWrap: "wrap", gap: 8, marginTop: 4 },
  disabled: { opacity: 0.6 },
});
