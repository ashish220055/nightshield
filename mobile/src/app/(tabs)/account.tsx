import { useState } from "react";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { router } from "expo-router";
import { useAuth } from "../../context/AuthContext";
import { colors, radii, spacing } from "../../theme/tokens";

export default function AccountScreen() {
  const { session, authMode, refreshSession, signOut } = useAuth();
  const [statusNote, setStatusNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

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
        <Text style={styles.title}>Account &amp; Session</Text>
        <Text style={styles.label}>Display Name: {session?.displayName ?? "Traveller"}</Text>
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
        <Text style={styles.sectionTitle}>Push Devices</Text>
        <Text style={styles.muted}>
          Multi-device Android FCM push registration and deregistration will be activated in
          Sub-Phase 4.
        </Text>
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
  title: { color: colors.textPrimary, fontSize: 20, fontWeight: "700", marginBottom: 4 },
  sectionTitle: { color: colors.textPrimary, fontSize: 17, fontWeight: "700" },
  label: { color: colors.textPrimary, fontSize: 15, fontWeight: "600" },
  muted: { color: colors.textSecondary, fontSize: 14, lineHeight: 20 },
  accent: { color: colors.accent, fontSize: 13, marginTop: 4 },
  actions: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm, marginTop: spacing.sm },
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
