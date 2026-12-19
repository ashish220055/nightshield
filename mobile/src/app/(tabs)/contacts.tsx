import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { useAuth } from "../../context/AuthContext";
import { ApiError } from "../../services/apiClient";
import {
  acceptContactInvite,
  createContact,
  declineContactInvite,
  deleteContact,
  fetchMockVerifications,
  listContacts,
  listIncomingInvites,
  verifyContact,
} from "../../services/contactService";
import { colors, radii, spacing } from "../../theme/tokens";
import type { NotificationChannel } from "../../types/api";

export default function ContactsScreen() {
  const { session, authMode } = useAuth();
  const queryClient = useQueryClient();
  const token = session?.idToken ?? "";

  const [name, setName] = useState("");
  const [relationship, setRelationship] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [useEmail, setUseEmail] = useState(true);
  const [usePush, setUsePush] = useState(true);
  const [useSms, setUseSms] = useState(false);
  const [otpByContact, setOtpByContact] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);

  const contactsQuery = useQuery({
    queryKey: ["contacts", session?.userId],
    queryFn: () => listContacts(token),
    enabled: Boolean(token),
  });

  const invitesQuery = useQuery({
    queryKey: ["contact-invites", session?.userId],
    queryFn: () => listIncomingInvites(token),
    enabled: Boolean(token),
  });

  const mockChallengesQuery = useQuery({
    queryKey: ["mock-verifications"],
    queryFn: fetchMockVerifications,
    enabled: authMode === "mock" && Boolean(token),
  });

  const contacts = contactsQuery.data?.items ?? [];
  const invites = invitesQuery.data?.items ?? [];
  const challenges = mockChallengesQuery.data?.items ?? [];

  const invalidateContacts = () => {
    void queryClient.invalidateQueries({ queryKey: ["contacts", session?.userId] });
    void queryClient.invalidateQueries({ queryKey: ["contact-invites", session?.userId] });
    void queryClient.invalidateQueries({ queryKey: ["mock-verifications"] });
  };

  const addMutation = useMutation({
    mutationFn: () => {
      const channels: NotificationChannel[] = [];
      if (useEmail) channels.push("EMAIL");
      if (usePush) channels.push("PUSH");
      if (useSms) channels.push("SMS");
      return createContact(token, {
        name: name.trim(),
        relationship: relationship.trim() || null,
        email: email.trim() || null,
        phone_e164: phone.trim() || null,
        notification_channels: channels,
      });
    },
    onSuccess: () => {
      setName("");
      setRelationship("");
      setEmail("");
      setPhone("");
      setFormError(null);
      invalidateContacts();
    },
    onError: (err) => {
      setFormError(err instanceof Error ? err.message : "Failed to add contact.");
    },
  });

  const verifyMutation = useMutation({
    mutationFn: ({ contactId, code }: { contactId: string; code: string }) =>
      verifyContact(token, contactId, code),
    onSuccess: invalidateContacts,
  });

  const deleteMutation = useMutation({
    mutationFn: (contactId: string) => deleteContact(token, contactId),
    onSuccess: invalidateContacts,
  });

  const acceptInviteMutation = useMutation({
    mutationFn: ({ ownerUserId, contactId }: { ownerUserId: string; contactId: string }) =>
      acceptContactInvite(token, ownerUserId, contactId),
    onSuccess: invalidateContacts,
  });

  const declineInviteMutation = useMutation({
    mutationFn: ({ ownerUserId, contactId }: { ownerUserId: string; contactId: string }) =>
      declineContactInvite(token, ownerUserId, contactId),
    onSuccess: invalidateContacts,
  });

  function handleAddContact() {
    if (!name.trim()) {
      setFormError("Contact name is required.");
      return;
    }
    if (!useEmail && !usePush && !useSms) {
      setFormError("Select at least one notification channel (Email, App Push, or SMS).");
      return;
    }
    setFormError(null);
    addMutation.mutate();
  }

  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={styles.container}
      refreshControl={
        <RefreshControl
          refreshing={contactsQuery.isRefetching}
          onRefresh={() => void contactsQuery.refetch()}
          tintColor={colors.accent}
        />
      }
    >
      <View style={styles.card}>
        <Text style={styles.title}>Add Trusted Contact</Text>
        <Text style={styles.muted}>
          Contacts must verify ownership via 6-digit OTP before they can receive NightShield alerts.
        </Text>

        <View style={styles.field}>
          <Text style={styles.label}>Name</Text>
          <TextInput
            style={styles.input}
            value={name}
            onChangeText={setName}
            placeholder="Priya"
            placeholderTextColor={colors.textSecondary}
          />
        </View>

        <View style={styles.field}>
          <Text style={styles.label}>Relationship (optional)</Text>
          <TextInput
            style={styles.input}
            value={relationship}
            onChangeText={setRelationship}
            placeholder="Sister / Friend"
            placeholderTextColor={colors.textSecondary}
          />
        </View>

        <View style={styles.chipRow}>
          <Pressable
            style={[styles.chip, useEmail && styles.chipSelected]}
            onPress={() => setUseEmail((prev) => !prev)}
          >
            <Text style={styles.chipText}>{useEmail ? "✓ Email" : "Email"}</Text>
          </Pressable>
          <Pressable
            style={[styles.chip, usePush && styles.chipSelected]}
            onPress={() => setUsePush((prev) => !prev)}
          >
            <Text style={styles.chipText}>{usePush ? "✓ App Push" : "App Push"}</Text>
          </Pressable>
          <Pressable
            style={[styles.chip, useSms && styles.chipSelected]}
            onPress={() => setUseSms((prev) => !prev)}
          >
            <Text style={styles.chipText}>{useSms ? "✓ SMS" : "SMS"}</Text>
          </Pressable>
        </View>

        {(useEmail || usePush) && (
          <View style={styles.field}>
            <Text style={styles.label}>Email</Text>
            <TextInput
              style={styles.input}
              value={email}
              onChangeText={setEmail}
              placeholder="priya@example.com"
              placeholderTextColor={colors.textSecondary}
              autoCapitalize="none"
              keyboardType="email-address"
            />
          </View>
        )}

        {useSms && (
          <View style={styles.field}>
            <Text style={styles.label}>Phone (E.164)</Text>
            <TextInput
              style={styles.input}
              value={phone}
              onChangeText={setPhone}
              placeholder="+919876543210"
              placeholderTextColor={colors.textSecondary}
              keyboardType="phone-pad"
            />
          </View>
        )}

        {formError && (
          <Text style={styles.danger} accessibilityRole="alert">
            {formError}
          </Text>
        )}

        <Pressable
          style={[styles.primaryButton, addMutation.isPending && styles.disabled]}
          disabled={addMutation.isPending}
          onPress={handleAddContact}
          accessibilityRole="button"
        >
          <Text style={styles.primaryButtonText}>
            {addMutation.isPending ? "Adding..." : "Add & Send OTP"}
          </Text>
        </Pressable>
      </View>

      <View style={styles.card}>
        <Text style={styles.title}>Saved Contacts ({contacts.length})</Text>

        {contactsQuery.isLoading && <ActivityIndicator color={colors.accent} />}

        {!contactsQuery.isLoading && contacts.length === 0 && (
          <Text style={styles.muted}>No trusted contacts added yet.</Text>
        )}

        {contacts.map((contact) => {
          const mockOtp = [...challenges]
            .reverse()
            .find((c) => c.contact_id === contact.contact_id)?.code;

          return (
            <View key={contact.contact_id} style={styles.contactItem}>
              <View style={styles.contactHeader}>
                <Text style={styles.contactName}>{contact.name}</Text>
                <View
                  style={[
                    styles.statusBadge,
                    contact.verification_status === "VERIFIED"
                      ? styles.badgeOk
                      : styles.badgeWarn,
                  ]}
                >
                  <Text
                    style={[
                      styles.badgeText,
                      contact.verification_status === "VERIFIED"
                        ? { color: colors.safeText }
                        : { color: colors.warnText },
                    ]}
                  >
                    {contact.verification_status}
                  </Text>
                </View>
              </View>

              <Text style={styles.muted}>
                Channels: {contact.notification_channels.join(", ")}
                {contact.app_push_linked ? " · App Push Linked" : ""}{" "}
                {contact.email ? `· ${contact.email}` : ""}
                {contact.phone_e164 ? ` · ${contact.phone_e164}` : ""}
              </Text>

              {contact.verification_status === "PENDING" && (
                <View style={styles.verifyBox}>
                  {authMode === "mock" && mockOtp && (
                    <Text style={styles.accent}>Demo OTP code: {mockOtp}</Text>
                  )}
                  <View style={styles.verifyRow}>
                    <TextInput
                      style={[styles.input, { flex: 1 }]}
                      value={otpByContact[contact.contact_id] ?? ""}
                      onChangeText={(text) =>
                        setOtpByContact((prev) => ({ ...prev, [contact.contact_id]: text }))
                      }
                      placeholder="6-digit OTP"
                      placeholderTextColor={colors.textSecondary}
                      keyboardType="number-pad"
                    />
                    <Pressable
                      style={styles.primaryButtonSmall}
                      disabled={verifyMutation.isPending}
                      onPress={() =>
                        verifyMutation.mutate({
                          contactId: contact.contact_id,
                          code: otpByContact[contact.contact_id] ?? "",
                        })
                      }
                    >
                      <Text style={styles.primaryButtonText}>Verify</Text>
                    </Pressable>
                  </View>
                </View>
              )}

              <Pressable
                style={styles.deleteButton}
                disabled={deleteMutation.isPending}
                onPress={() => deleteMutation.mutate(contact.contact_id)}
              >
                <Text style={styles.deleteText}>Remove Contact</Text>
              </Pressable>
            </View>
          );
        })}

        {(verifyMutation.isError || deleteMutation.isError) && (
          <Text style={styles.danger} accessibilityRole="alert">
            {(verifyMutation.error instanceof ApiError && verifyMutation.error.message) ||
              (deleteMutation.error instanceof ApiError && deleteMutation.error.message) ||
              "Contact update failed."}
          </Text>
        )}
      </View>

      {invites.length > 0 && (
        <View style={styles.card}>
          <Text style={styles.title}>Incoming Contact Invites ({invites.length})</Text>
          <Text style={styles.muted}>
            Accept to receive instant Android FCM safety alerts and emails when these travellers
            need help.
          </Text>
          {invites.map((invite) => (
            <View key={`${invite.owner_user_id}:${invite.contact_id}`} style={styles.contactItem}>
              <View style={styles.contactHeader}>
                <Text style={styles.contactName}>{invite.traveller_display_name}</Text>
                <Text style={styles.accent}>{invite.verification_status}</Text>
              </View>
              <Text style={styles.muted}>
                {invite.relationship ? `${invite.relationship} · ` : ""}
                Channels: {invite.notification_channels.join(", ")}
              </Text>
              <View style={styles.verifyRow}>
                {invite.verification_status === "PENDING" && (
                  <Pressable
                    style={[styles.primaryButtonSmall, { flex: 1 }]}
                    disabled={acceptInviteMutation.isPending}
                    onPress={() =>
                      acceptInviteMutation.mutate({
                        ownerUserId: invite.owner_user_id,
                        contactId: invite.contact_id,
                      })
                    }
                    accessibilityRole="button"
                  >
                    <Text style={styles.primaryButtonText}>Accept Invite</Text>
                  </Pressable>
                )}
                <Pressable
                  style={styles.deleteButton}
                  disabled={declineInviteMutation.isPending}
                  onPress={() =>
                    declineInviteMutation.mutate({
                      ownerUserId: invite.owner_user_id,
                      contactId: invite.contact_id,
                    })
                  }
                >
                  <Text style={styles.deleteText}>Decline</Text>
                </Pressable>
              </View>
            </View>
          ))}
        </View>
      )}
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
  title: { color: colors.textPrimary, fontSize: 19, fontWeight: "700" },
  field: { gap: 4 },
  label: { color: colors.textPrimary, fontSize: 14, fontWeight: "600" },
  muted: { color: colors.textSecondary, fontSize: 13, lineHeight: 19 },
  accent: { color: colors.accent, fontSize: 13, fontWeight: "600" },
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
  chipRow: { flexDirection: "row", gap: 8 },
  chip: {
    backgroundColor: colors.bgPrimary,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.full,
    paddingHorizontal: 14,
    paddingVertical: 8,
  },
  chipSelected: {
    borderColor: colors.accent,
    backgroundColor: "rgba(56, 189, 248, 0.2)",
  },
  chipText: { color: colors.textPrimary, fontSize: 13, fontWeight: "600" },
  primaryButton: {
    backgroundColor: colors.accentStrong,
    borderColor: colors.accent,
    borderWidth: 1,
    borderRadius: radii.sm,
    minHeight: 48,
    alignItems: "center",
    justifyContent: "center",
  },
  primaryButtonSmall: {
    backgroundColor: colors.accentStrong,
    borderColor: colors.accent,
    borderWidth: 1,
    borderRadius: radii.sm,
    paddingHorizontal: 16,
    minHeight: 44,
    alignItems: "center",
    justifyContent: "center",
  },
  primaryButtonText: { color: colors.textPrimary, fontSize: 15, fontWeight: "700" },
  contactItem: {
    backgroundColor: colors.bgPrimary,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.sm,
    padding: spacing.sm,
    gap: 8,
  },
  contactHeader: { flexDirection: "row", justifyContent: "space-between", alignItems: "center" },
  contactName: { color: colors.textPrimary, fontSize: 16, fontWeight: "700" },
  statusBadge: { paddingHorizontal: 10, paddingVertical: 3, borderRadius: radii.full },
  badgeOk: { backgroundColor: colors.safe },
  badgeWarn: { backgroundColor: colors.warn },
  badgeText: { fontSize: 11, fontWeight: "700" },
  verifyBox: { gap: 6 },
  verifyRow: { flexDirection: "row", gap: 8, alignItems: "center" },
  deleteButton: { alignSelf: "flex-start", paddingVertical: 4 },
  deleteText: { color: colors.danger, fontSize: 13, fontWeight: "600" },
  disabled: { opacity: 0.6 },
});
