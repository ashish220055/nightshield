import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Pressable, Share, StyleSheet, Switch, Text, View } from "react-native";
import { ApiError } from "../services/apiClient";
import {
  buildPublicShareUrl,
  createShare,
  listShares,
  revokeShare,
} from "../services/shareService";
import { colors, radii, spacing } from "../theme/tokens";
import type { CreateShareResponse, ShareSummary } from "../types/api";

interface TemporarySharePanelProps {
  token: string;
  journeyId: string;
  isActiveOrDraft: boolean;
  consentEnabled: boolean;
}

const DURATION_OPTIONS = [
  { label: "15m", seconds: 900 },
  { label: "1h", seconds: 3600 },
  { label: "2h", seconds: 7200 },
  { label: "4h", seconds: 14400 },
];

export function TemporarySharePanel({
  token,
  journeyId,
  isActiveOrDraft,
  consentEnabled,
}: TemporarySharePanelProps) {
  const queryClient = useQueryClient();
  const [durationSeconds, setDurationSeconds] = useState(3600);
  const [includeDestination, setIncludeDestination] = useState(true);
  const [includeLocation, setIncludeLocation] = useState(false);
  const [latestCreated, setLatestCreated] = useState<CreateShareResponse | null>(null);
  const [shareNote, setShareNote] = useState<string | null>(null);
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    const timer = setInterval(() => setNowMs(Date.now()), 30_000);
    return () => clearInterval(timer);
  }, []);

  const sharesQuery = useQuery({
    queryKey: ["journey-shares", journeyId],
    queryFn: () => listShares(token, journeyId),
    enabled: Boolean(token && journeyId),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      createShare(token, journeyId, {
        expires_in_seconds: durationSeconds,
        include_location: Boolean(consentEnabled && includeLocation),
        include_destination: includeDestination,
      }),
    onSuccess: (created) => {
      setLatestCreated(created);
      setShareNote(null);
      void queryClient.invalidateQueries({ queryKey: ["journey-shares", journeyId] });
      void queryClient.invalidateQueries({ queryKey: ["journey-events", journeyId] });
    },
  });

  const revokeMutation = useMutation({
    mutationFn: (shareId: string) => revokeShare(token, journeyId, shareId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["journey-shares", journeyId] });
      void queryClient.invalidateQueries({ queryKey: ["journey-events", journeyId] });
    },
  });

  const shares = sharesQuery.data?.items ?? [];
  const effectiveIncludeLocation = Boolean(consentEnabled && includeLocation);

  async function handleSystemShare(created: CreateShareResponse) {
    const publicUrl = buildPublicShareUrl(created.share_path);
    try {
      await Share.share({
        title: "NightShield Live Safety Link",
        message: `Track my NightShield journey safely (expires ${new Date(created.expires_at).toLocaleTimeString()}): ${publicUrl}`,
        url: publicUrl,
      });
      setShareNote("Share sheet opened.");
    } catch {
      setShareNote(`Share URL ready: ${publicUrl}`);
    }
  }

  function renderShareStatus(share: ShareSummary): string {
    if (share.revoked) return "REVOKED";
    if (Date.parse(share.expires_at) <= nowMs) return "EXPIRED";
    return "ACTIVE";
  }

  return (
    <View style={styles.card}>
      <Text style={styles.sectionTitle}>Temporary Tracking Share Links</Text>
      <Text style={styles.muted}>
        Generate an expiring, revocable link for trusted contacts. Raw tokens are shown only once at
        creation and expose zero personal email, phone, or contact lists.
      </Text>

      {isActiveOrDraft && (
        <View style={styles.builder}>
          <Text style={styles.label}>Link expires after</Text>
          <View style={styles.chips}>
            {DURATION_OPTIONS.map((opt) => {
              const selected = durationSeconds === opt.seconds;
              return (
                <Pressable
                  key={opt.seconds}
                  style={[styles.chip, selected && styles.chipSelected]}
                  onPress={() => setDurationSeconds(opt.seconds)}
                >
                  <Text style={styles.chipText}>{opt.label}</Text>
                </Pressable>
              );
            })}
          </View>

          <View style={styles.switchRow}>
            <Text style={styles.label}>Include destination label</Text>
            <Switch value={includeDestination} onValueChange={setIncludeDestination} />
          </View>

          <View style={styles.switchRow}>
            <View style={styles.switchLabelWrap}>
              <Text style={styles.label}>Include latest location pin</Text>
              {!consentEnabled && (
                <Text style={styles.smallMuted}>Enable location consent above first.</Text>
              )}
            </View>
            <Switch
              value={effectiveIncludeLocation}
              disabled={!consentEnabled}
              onValueChange={setIncludeLocation}
              accessibilityLabel="Include latest location pin"
            />
          </View>

          <Pressable
            style={[styles.primaryButton, createMutation.isPending && styles.disabled]}
            disabled={createMutation.isPending}
            onPress={() => createMutation.mutate()}
            accessibilityRole="button"
          >
            <Text style={styles.primaryButtonText}>
              {createMutation.isPending ? "Generating Link..." : "Create Expiring Share Link"}
            </Text>
          </Pressable>

          {createMutation.isError && (
            <Text style={styles.danger} accessibilityRole="alert">
              {createMutation.error instanceof ApiError
                ? createMutation.error.message
                : "Could not create share link."}
            </Text>
          )}
        </View>
      )}

      {latestCreated && (
        <View style={styles.createdBox}>
          <Text style={styles.itemTitle}>New Share Link Created (One-Time URL)</Text>
          <Text style={styles.mono}>{buildPublicShareUrl(latestCreated.share_path)}</Text>
          <Text style={styles.smallMuted}>
            Expires: {new Date(latestCreated.expires_at).toLocaleString()}
          </Text>
          <Pressable
            style={styles.button}
            onPress={() => void handleSystemShare(latestCreated)}
            accessibilityRole="button"
          >
            <Text style={styles.buttonText}>Share Link via Android</Text>
          </Pressable>
          {shareNote && <Text style={styles.accent}>{shareNote}</Text>}
        </View>
      )}

      <Text style={styles.label}>Active &amp; Past Links ({shares.length})</Text>
      {shares.length === 0 ? (
        <Text style={styles.smallMuted}>No temporary share links created for this journey.</Text>
      ) : (
        shares.map((share) => {
          const status = renderShareStatus(share);
          return (
            <View key={share.share_id} style={styles.shareItem}>
              <View style={styles.shareMeta}>
                <Text style={styles.itemTitle}>
                  {status} &middot; {share.permissions.include_location ? "Location" : "No GPS"} /{" "}
                  {share.permissions.include_destination ? "Destination" : "Private Dest"}
                </Text>
                <Text style={styles.smallMuted}>
                  Expires {new Date(share.expires_at).toLocaleString()}
                </Text>
              </View>
              {status === "ACTIVE" && (
                <Pressable
                  style={styles.revokeButton}
                  disabled={revokeMutation.isPending}
                  onPress={() => revokeMutation.mutate(share.share_id)}
                  accessibilityRole="button"
                >
                  <Text style={styles.revokeText}>Revoke Link</Text>
                </Pressable>
              )}
            </View>
          );
        })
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
  sectionTitle: { color: colors.textPrimary, fontSize: 17, fontWeight: "700" },
  muted: { color: colors.textSecondary, fontSize: 13, lineHeight: 19 },
  smallMuted: { color: colors.textSecondary, fontSize: 12, lineHeight: 17 },
  builder: { gap: spacing.xs, marginVertical: 4 },
  label: { color: colors.textPrimary, fontSize: 14, fontWeight: "600" },
  chips: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  chip: {
    backgroundColor: colors.bgPrimary,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.full,
    paddingHorizontal: 14,
    paddingVertical: 7,
  },
  chipSelected: {
    backgroundColor: colors.accentStrong,
    borderColor: colors.accent,
  },
  chipText: { color: colors.textPrimary, fontSize: 13, fontWeight: "600" },
  switchRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 12,
  },
  switchLabelWrap: { flex: 1 },
  primaryButton: {
    backgroundColor: colors.accentStrong,
    borderColor: colors.accent,
    borderWidth: 1,
    borderRadius: radii.sm,
    minHeight: 44,
    alignItems: "center",
    justifyContent: "center",
    marginTop: 4,
  },
  primaryButtonText: { color: colors.textPrimary, fontWeight: "700", fontSize: 14 },
  disabled: { opacity: 0.55 },
  createdBox: {
    backgroundColor: colors.bgPrimary,
    borderColor: colors.accent,
    borderWidth: 1,
    borderRadius: radii.sm,
    padding: spacing.sm,
    gap: 6,
  },
  itemTitle: { color: colors.textPrimary, fontSize: 13, fontWeight: "700" },
  mono: { color: colors.accent, fontSize: 12 },
  button: {
    backgroundColor: colors.bgElevated,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.sm,
    paddingHorizontal: 12,
    minHeight: 40,
    alignItems: "center",
    justifyContent: "center",
  },
  buttonText: { color: colors.textPrimary, fontSize: 13, fontWeight: "600" },
  shareItem: {
    borderTopColor: colors.border,
    borderTopWidth: 1,
    paddingTop: 8,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
  },
  shareMeta: { flex: 1, gap: 2 },
  revokeButton: {
    borderColor: colors.danger,
    backgroundColor: "rgba(239, 68, 68, 0.14)",
    borderWidth: 1,
    borderRadius: radii.sm,
    paddingHorizontal: 10,
    minHeight: 36,
    justifyContent: "center",
  },
  revokeText: { color: colors.danger, fontSize: 12, fontWeight: "700" },
  accent: { color: colors.accent, fontSize: 12 },
  danger: { color: colors.danger, fontSize: 13 },
});
