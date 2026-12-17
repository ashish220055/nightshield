import { Pressable, StyleSheet, Switch, Text, View } from "react-native";
import {
  formatLocationFreshness,
  type LastLocationReading,
  type TrackingUiMode,
} from "../hooks/useMobileLocationSharing";
import { isExpoGoRuntime } from "../services/pushNotifications";
import { colors, radii, spacing } from "../theme/tokens";

interface LocationSharingPanelProps {
  consentEnabled: boolean;
  isNonTerminal: boolean;
  isUpdatingConsent: boolean;
  consentError?: string | null;
  effectiveMode: TrackingUiMode;
  statusMessage: string | null;
  lastReading: LastLocationReading | null;
  freshness: ReturnType<typeof formatLocationFreshness> | null;
  onToggleConsent: (nextEnabled: boolean) => void;
  onShareOnce: () => void;
  onStartForeground: () => void;
  onStartBackground: () => void;
  onStopTracking: () => void;
}

function getStatusBadge(mode: TrackingUiMode, consentEnabled: boolean): {
  label: string;
  tone: "ok" | "warn" | "muted";
} {
  if (!consentEnabled || mode === "off") {
    return { label: "Sharing Off", tone: "muted" };
  }
  if (mode === "background") {
    return { label: "Background Service Active", tone: "ok" };
  }
  if (mode === "foreground") {
    return { label: "Foreground Active (While Open)", tone: "ok" };
  }
  if (mode === "denied") {
    return { label: "Permission Denied", tone: "warn" };
  }
  if (mode === "error") {
    return { label: "Upload Degraded", tone: "warn" };
  }
  if (mode === "requesting") {
    return { label: "Requesting Location...", tone: "muted" };
  }
  return { label: "Consent Ready (Idle)", tone: "muted" };
}

export function LocationSharingPanel({
  consentEnabled,
  isNonTerminal,
  isUpdatingConsent,
  consentError,
  effectiveMode,
  statusMessage,
  lastReading,
  freshness,
  onToggleConsent,
  onShareOnce,
  onStartForeground,
  onStartBackground,
  onStopTracking,
}: LocationSharingPanelProps) {
  const badge = getStatusBadge(effectiveMode, consentEnabled);
  const isContinuous = effectiveMode === "foreground" || effectiveMode === "background";
  const expoGo = isExpoGoRuntime();

  return (
    <View style={styles.card}>
      <View style={styles.headerRow}>
        <Text style={styles.sectionTitle}>Optional Location Sharing</Text>
        <View
          style={[
            styles.badge,
            badge.tone === "ok"
              ? styles.badgeOk
              : badge.tone === "warn"
                ? styles.badgeWarn
                : styles.badgeMuted,
          ]}
        >
          <Text style={styles.badgeText}>{badge.label}</Text>
        </View>
      </View>

      <Text style={styles.muted}>
        Opt-in only: location is never required for check-ins or SOS. Stored coordinates expire
        automatically after 24 hours and stop immediately when consent is turned off or the journey
        ends.
      </Text>

      {isNonTerminal ? (
        <View style={styles.consentRow}>
          <View style={styles.consentCopy}>
            <Text style={styles.label}>Enable live location consent</Text>
            <Text style={styles.smallMuted}>
              Required before capturing GPS or allowing location inside share links.
            </Text>
          </View>
          <Switch
            value={consentEnabled}
            disabled={isUpdatingConsent}
            onValueChange={onToggleConsent}
            accessibilityLabel="Enable live location consent"
          />
        </View>
      ) : (
        <Text style={styles.smallMuted}>
          Journey has ended; location uploads and sharing are permanently stopped.
        </Text>
      )}

      {consentError && (
        <Text style={styles.danger} accessibilityRole="alert">
          {consentError}
        </Text>
      )}

      {consentEnabled && isNonTerminal && (
        <View style={styles.controlsBox}>
          <Text style={styles.smallMuted}>
            Android requests &quot;While using the app&quot; permission first, and only asks for
            &quot;Allow all the time&quot; if you start background tracking. If battery optimization
            pauses updates, check-ins on the server still proceed reliably.
          </Text>

          {expoGo && (
            <Text style={styles.infoNote}>
              Expo Go supports single-point &amp; foreground sharing while open. Background
              foreground-service tracking requires an EAS Android development build.
            </Text>
          )}

          <View style={styles.actionRow}>
            <Pressable style={styles.button} onPress={onShareOnce} accessibilityRole="button">
              <Text style={styles.buttonText}>Share Once Now</Text>
            </Pressable>

            {!isContinuous ? (
              <>
                <Pressable
                  style={styles.button}
                  onPress={onStartForeground}
                  accessibilityRole="button"
                >
                  <Text style={styles.buttonText}>Start Foreground Sharing</Text>
                </Pressable>
                <Pressable
                  style={styles.primaryButton}
                  onPress={onStartBackground}
                  accessibilityRole="button"
                >
                  <Text style={styles.primaryButtonText}>Start Background Service</Text>
                </Pressable>
              </>
            ) : (
              <Pressable
                style={styles.dangerButton}
                onPress={onStopTracking}
                accessibilityRole="button"
              >
                <Text style={styles.dangerButtonText}>Stop Sharing</Text>
              </Pressable>
            )}
          </View>
        </View>
      )}

      {statusMessage && <Text style={styles.accentText}>{statusMessage}</Text>}

      {lastReading && (
        <View style={styles.readingBox}>
          <Text style={styles.label}>
            Last update: {freshness?.label ?? "Recorded"} ({lastReading.latitude.toFixed(4)},{" "}
            {lastReading.longitude.toFixed(4)})
          </Text>
          <Text style={styles.smallMuted}>
            Accuracy &plusmn;{Math.round(lastReading.accuracyMeters)}m &middot;{" "}
            {new Date(lastReading.recordedAt).toLocaleTimeString()}
          </Text>
          {freshness?.isStale && (
            <Text style={styles.warnText}>
              Reading is older than 3 minutes; background OS limits or poor GPS signal may be
              pausing updates.
            </Text>
          )}
        </View>
      )}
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
    gap: spacing.xs,
  },
  headerRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
    flexWrap: "wrap",
  },
  sectionTitle: { color: colors.textPrimary, fontSize: 17, fontWeight: "700" },
  badge: {
    borderRadius: radii.full,
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderWidth: 1,
  },
  badgeOk: {
    backgroundColor: "rgba(34, 197, 94, 0.16)",
    borderColor: colors.safe,
  },
  badgeWarn: {
    backgroundColor: "rgba(245, 158, 11, 0.18)",
    borderColor: colors.warn,
  },
  badgeMuted: {
    backgroundColor: colors.bgElevated,
    borderColor: colors.border,
  },
  badgeText: { color: colors.textPrimary, fontSize: 12, fontWeight: "700" },
  muted: { color: colors.textSecondary, fontSize: 13, lineHeight: 19 },
  smallMuted: { color: colors.textSecondary, fontSize: 12, lineHeight: 17 },
  consentRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 12,
    paddingVertical: 6,
  },
  consentCopy: { flex: 1, gap: 2 },
  label: { color: colors.textPrimary, fontSize: 14, fontWeight: "600" },
  controlsBox: { gap: spacing.xs, marginTop: 4 },
  infoNote: {
    color: colors.accent,
    fontSize: 12,
    backgroundColor: colors.bgPrimary,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.sm,
    padding: spacing.xs,
  },
  actionRow: { flexDirection: "row", flexWrap: "wrap", gap: 8, marginTop: 4 },
  button: {
    backgroundColor: colors.bgElevated,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.sm,
    paddingHorizontal: 12,
    minHeight: 42,
    justifyContent: "center",
  },
  buttonText: { color: colors.textPrimary, fontSize: 13, fontWeight: "600" },
  primaryButton: {
    backgroundColor: colors.accentStrong,
    borderColor: colors.accent,
    borderWidth: 1,
    borderRadius: radii.sm,
    paddingHorizontal: 12,
    minHeight: 42,
    justifyContent: "center",
  },
  primaryButtonText: { color: colors.textPrimary, fontSize: 13, fontWeight: "700" },
  dangerButton: {
    backgroundColor: "rgba(239, 68, 68, 0.14)",
    borderColor: colors.danger,
    borderWidth: 1,
    borderRadius: radii.sm,
    paddingHorizontal: 12,
    minHeight: 42,
    justifyContent: "center",
  },
  dangerButtonText: { color: colors.danger, fontSize: 13, fontWeight: "700" },
  accentText: { color: colors.accent, fontSize: 13 },
  danger: { color: colors.danger, fontSize: 13 },
  warnText: { color: colors.warn, fontSize: 12 },
  readingBox: {
    backgroundColor: colors.bgPrimary,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.sm,
    padding: spacing.sm,
    gap: 2,
    marginTop: 4,
  },
});
