import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { router } from "expo-router";
import { useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { useAuth } from "../../context/AuthContext";
import { ApiError } from "../../services/apiClient";
import {
  isExpoGoRuntime,
  requestAndRegisterPushDevice,
} from "../../services/pushNotifications";
import { fetchMe, updateMe } from "../../services/userService";
import { colors, radii, spacing } from "../../theme/tokens";

export default function AccountScreen() {
  const { session, authMode, refreshSession, signOut } = useAuth();
  const queryClient = useQueryClient();
  const token = session?.idToken ?? "";

  const meQuery = useQuery({
    queryKey: ["me", session?.userId],
    queryFn: () => fetchMe(token),
    enabled: Boolean(token),
  });

  const [draftDisplayName, setDraftDisplayName] = useState<string | null>(null);
  const [draftTimezone, setDraftTimezone] = useState<string | null>(null);
  const [statusNote, setStatusNote] = useState<string | null>(null);
  const [pushStatus, setPushStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const displayName = draftDisplayName ?? meQuery.data?.display_name ?? "";
  const timezone = draftTimezone ?? meQuery.data?.timezone ?? "Asia/Kolkata";

  const saveMutation = useMutation({
    mutationFn: () =>
      updateMe(token, {
        display_name: displayName.trim(),
        timezone: timezone.trim(),
      }),
    onSuccess: (updated) => {
      setDraftDisplayName(updated.display_name);
      setDraftTimezone(updated.timezone);
      setStatusNote("Profile saved.");
      void queryClient.invalidateQueries({ queryKey: ["me", session?.userId] });
    },
    onError: (err) => {
      setStatusNote(err instanceof ApiError ? err.message : "Could not save profile.");
    },
  });

  async function handleRefreshSession() {
    setBusy(true);
    setStatusNote(null);
    try {
      const updated = await refreshSession();
      setStatusNote(
        updated
          ? `Session verified (expires ${new Date(updated.expiresAtEpoch * 1000).toISOString()}).`
          : "Session expired; please sign in again.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function handleSignOut() {
    setBusy(true);
    try {
      await signOut();
      router.replace("/sign-in");
    } finally {
      setBusy(false);
    }
  }

  const expiresIso = session
    ? new Date(session.expiresAtEpoch * 1000).toISOString()
    : "Unavailable";

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.container}>
      <View style={styles.card}>
        <Text style={styles.title}>Profile &amp; Preferences</Text>
        {meQuery.isLoading ? (
          <ActivityIndicator color={colors.accent} />
        ) : (
          <>
            <View style={styles.field}>
              <Text style={styles.label}>Display name</Text>
              <TextInput
                style={styles.input}
                value={displayName}
                onChangeText={setDraftDisplayName}
                placeholder="Traveller"
                placeholderTextColor={colors.textSecondary}
              />
            </View>

            <View style={styles.field}>
              <Text style={styles.label}>IANA Timezone</Text>
              <TextInput
                style={styles.input}
                value={timezone}
                onChangeText={setDraftTimezone}
                placeholder="Asia/Kolkata"
                placeholderTextColor={colors.textSecondary}
                autoCapitalize="none"
              />
            </View>

            <Pressable
              style={[styles.primaryButton, saveMutation.isPending && styles.buttonDisabled]}
              disabled={saveMutation.isPending}
              onPress={() => saveMutation.mutate()}
            >
              <Text style={styles.buttonText}>
                {saveMutation.isPending ? "Saving..." : "Save Profile"}
              </Text>
            </Pressable>
          </>
        )}
      </View>

      <View style={styles.card}>
        <Text style={styles.title}>Session &amp; Security</Text>
        <Text style={styles.muted}>Email: {session?.email ?? "—"}</Text>
        <Text style={styles.muted}>Subject ID: {session?.userId ?? "—"}</Text>
        <Text style={styles.muted}>Auth Mode: {authMode.toUpperCase()} (SecureStore)</Text>
        <Text style={styles.muted}>Token Expires: {expiresIso}</Text>

        {statusNote && <Text style={styles.accent}>{statusNote}</Text>}

        <View style={styles.actions}>
          <Pressable
            style={[styles.button, busy && styles.buttonDisabled]}
            disabled={busy}
            onPress={() => void handleRefreshSession()}
          >
            <Text style={styles.buttonText}>Refresh Session</Text>
          </Pressable>

          <Pressable
            style={[styles.dangerButton, busy && styles.buttonDisabled]}
            disabled={busy}
            onPress={() => void handleSignOut()}
          >
            <Text style={styles.dangerButtonText}>Sign Out</Text>
          </Pressable>
        </View>
      </View>

      <View style={styles.card}>
        <Text style={styles.sectionTitle}>Push Devices (Android FCM via AWS SNS)</Text>
        <Text style={styles.muted}>
          Registers this installation for remote check-in reminders, overdue notices, and
          escalation alerts across multiple devices per account.
        </Text>
        {isExpoGoRuntime() && (
          <Text style={styles.muted}>
            Expo Go detected: remote FCM push requires an EAS Android development build. Local
            check-in reminders remain supported.
          </Text>
        )}
        {pushStatus && <Text style={styles.accent}>{pushStatus}</Text>}
        <Pressable
          style={[styles.button, busy && styles.buttonDisabled]}
          disabled={busy || !token}
          onPress={() => {
            setBusy(true);
            void requestAndRegisterPushDevice(token)
              .then((res) => setPushStatus(res.message))
              .finally(() => setBusy(false));
          }}
        >
          <Text style={styles.buttonText}>Register / Refresh Push Token</Text>
        </Pressable>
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
    gap: spacing.xs,
  },
  title: { color: colors.textPrimary, fontSize: 19, fontWeight: "700", marginBottom: 4 },
  sectionTitle: { color: colors.textPrimary, fontSize: 17, fontWeight: "700" },
  field: { gap: 4, marginBottom: 6 },
  label: { color: colors.textPrimary, fontSize: 14, fontWeight: "600" },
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
  muted: { color: colors.textSecondary, fontSize: 14, lineHeight: 20 },
  accent: { color: colors.accent, fontSize: 13, marginTop: 4 },
  actions: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm, marginTop: spacing.sm },
  primaryButton: {
    backgroundColor: colors.accentStrong,
    borderColor: colors.accent,
    borderWidth: 1,
    borderRadius: radii.sm,
    minHeight: 46,
    alignItems: "center",
    justifyContent: "center",
  },
  button: {
    backgroundColor: colors.bgElevated,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.sm,
    paddingHorizontal: 14,
    paddingVertical: 11,
    minHeight: 44,
    justifyContent: "center",
  },
  buttonText: { color: colors.textPrimary, fontWeight: "600" },
  dangerButton: {
    backgroundColor: colors.dangerStrong,
    borderColor: colors.danger,
    borderWidth: 1,
    borderRadius: radii.sm,
    paddingHorizontal: 14,
    paddingVertical: 11,
    minHeight: 44,
    justifyContent: "center",
  },
  dangerButtonText: { color: colors.textPrimary, fontWeight: "700" },
  buttonDisabled: { opacity: 0.6 },
});
