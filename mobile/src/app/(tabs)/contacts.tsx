import { StyleSheet, Text, View } from "react-native";
import { colors, radii, spacing } from "../../theme/tokens";

export default function ContactsScreen() {
  return (
    <View style={styles.screen}>
      <View style={styles.card}>
        <Text style={styles.title}>Trusted Contacts</Text>
        <Text style={styles.muted}>
          Trusted contact setup and verification will be enabled in Milestone 9.5 Sub-Phase 3.
        </Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bgPrimary, padding: spacing.md },
  card: {
    backgroundColor: colors.bgSurface,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.md,
    padding: spacing.md,
    gap: spacing.xs,
  },
  title: { color: colors.textPrimary, fontSize: 18, fontWeight: "700" },
  muted: { color: colors.textSecondary, fontSize: 14, lineHeight: 20 },
});
