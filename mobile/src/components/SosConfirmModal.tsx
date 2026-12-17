import { useState } from "react";
import {
  ActivityIndicator,
  Modal,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { colors, radii, spacing } from "../theme/tokens";

interface SosConfirmModalProps {
  visible: boolean;
  isSubmitting: boolean;
  errorMessage?: string | null;
  destinationLabel: string;
  contactCount: number;
  onConfirm: (note: string) => void;
  onClose: () => void;
}

export function SosConfirmModal({
  visible,
  isSubmitting,
  errorMessage,
  destinationLabel,
  contactCount,
  onConfirm,
  onClose,
}: SosConfirmModalProps) {
  const [acknowledged, setAcknowledged] = useState(false);
  const [note, setNote] = useState("");

  function handleClose() {
    if (isSubmitting) return;
    setAcknowledged(false);
    setNote("");
    onClose();
  }

  function handleSend() {
    if (!acknowledged || isSubmitting) return;
    onConfirm(note.trim());
  }

  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={handleClose}>
      <View style={styles.backdrop}>
        <ScrollView contentContainerStyle={styles.scrollWrap}>
          <View style={styles.dialog} accessibilityViewIsModal>
            <Text style={styles.title}>Confirm Urgent SOS Alert</Text>

            <Text style={styles.body}>
              Triggering SOS for <Text style={styles.bold}>{destinationLabel}</Text> immediately
              moves this journey to <Text style={styles.bold}>ESCALATING</Text> and alerts your{" "}
              <Text style={styles.bold}>{contactCount}</Text> verified contact
              {contactCount === 1 ? "" : "s"}.
            </Text>

            <View style={styles.warningBox}>
              <Text style={styles.warningText}>
                Important safety limitation: NightShield notifies your designated trusted contacts
                only. It does NOT dispatch police or ambulance services. If you are in immediate
                physical danger, call local emergency services (e.g. 112 or 911) directly.
              </Text>
            </View>

            <View style={styles.field}>
              <Text style={styles.label}>Optional context note (max 280 chars)</Text>
              <TextInput
                style={styles.input}
                value={note}
                onChangeText={setNote}
                maxLength={280}
                placeholder="Example: Stopped near main gate, please call me"
                placeholderTextColor={colors.textSecondary}
                editable={!isSubmitting}
              />
            </View>

            <Pressable
              style={styles.ackRow}
              onPress={() => !isSubmitting && setAcknowledged((prev) => !prev)}
              accessibilityRole="checkbox"
              accessibilityState={{ checked: acknowledged }}
            >
              <View style={[styles.checkbox, acknowledged && styles.checkboxChecked]}>
                {acknowledged && <Text style={styles.checkmark}>✓</Text>}
              </View>
              <Text style={styles.ackText}>
                I confirm this is intentional and want NightShield to immediately notify my trusted
                contacts.
              </Text>
            </Pressable>

            {errorMessage && (
              <Text style={styles.danger} accessibilityRole="alert">
                {errorMessage}
              </Text>
            )}

            <View style={styles.actions}>
              <Pressable
                style={styles.cancelButton}
                disabled={isSubmitting}
                onPress={handleClose}
                accessibilityRole="button"
              >
                <Text style={styles.cancelText}>Cancel</Text>
              </Pressable>

              <Pressable
                style={[
                  styles.sosButton,
                  (!acknowledged || isSubmitting) && styles.disabled,
                ]}
                disabled={!acknowledged || isSubmitting}
                onPress={handleSend}
                accessibilityRole="button"
              >
                {isSubmitting ? (
                  <ActivityIndicator color={colors.textPrimary} />
                ) : (
                  <Text style={styles.sosText}>Send SOS Alert Now</Text>
                )}
              </Pressable>
            </View>
          </View>
        </ScrollView>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: {
    flex: 1,
    backgroundColor: "rgba(2, 6, 23, 0.8)",
    justifyContent: "center",
  },
  scrollWrap: {
    flexGrow: 1,
    justifyContent: "center",
    padding: spacing.md,
  },
  dialog: {
    backgroundColor: colors.bgSurface,
    borderColor: colors.danger,
    borderWidth: 1,
    borderRadius: radii.md,
    padding: spacing.md,
    gap: spacing.sm,
  },
  title: { color: colors.danger, fontSize: 20, fontWeight: "800" },
  body: { color: colors.textPrimary, fontSize: 14, lineHeight: 20 },
  bold: { fontWeight: "700" },
  warningBox: {
    backgroundColor: "rgba(251, 191, 36, 0.12)",
    borderColor: colors.warn,
    borderWidth: 1,
    borderRadius: radii.sm,
    padding: spacing.sm,
  },
  warningText: { color: colors.warn, fontSize: 13, lineHeight: 19 },
  field: { gap: 4 },
  label: { color: colors.textPrimary, fontSize: 13, fontWeight: "600" },
  input: {
    backgroundColor: colors.bgPrimary,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.sm,
    color: colors.textPrimary,
    paddingHorizontal: 12,
    paddingVertical: 10,
    fontSize: 14,
  },
  ackRow: { flexDirection: "row", gap: 10, alignItems: "flex-start", paddingVertical: 4 },
  checkbox: {
    width: 24,
    height: 24,
    borderRadius: 6,
    borderColor: colors.border,
    borderWidth: 2,
    backgroundColor: colors.bgPrimary,
    alignItems: "center",
    justifyContent: "center",
    marginTop: 2,
  },
  checkboxChecked: {
    backgroundColor: colors.dangerStrong,
    borderColor: colors.danger,
  },
  checkmark: { color: colors.textPrimary, fontSize: 14, fontWeight: "800" },
  ackText: { color: colors.textPrimary, fontSize: 13, lineHeight: 19, flex: 1 },
  danger: { color: colors.danger, fontSize: 13 },
  actions: {
    flexDirection: "row",
    justifyContent: "flex-end",
    flexWrap: "wrap",
    gap: spacing.sm,
    marginTop: 6,
  },
  cancelButton: {
    backgroundColor: colors.bgElevated,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.sm,
    paddingHorizontal: 16,
    minHeight: 46,
    justifyContent: "center",
  },
  cancelText: { color: colors.textPrimary, fontWeight: "600" },
  sosButton: {
    backgroundColor: colors.dangerStrong,
    borderColor: colors.danger,
    borderWidth: 1,
    borderRadius: radii.sm,
    paddingHorizontal: 16,
    minHeight: 46,
    justifyContent: "center",
    alignItems: "center",
  },
  sosText: { color: colors.textPrimary, fontWeight: "800" },
  disabled: { opacity: 0.5 },
});
