import { useState } from "react";
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { Link, Redirect, router } from "expo-router";
import { useAuth } from "../../context/AuthContext";
import { colors, radii, spacing } from "../../theme/tokens";

export default function SignInScreen() {
  const { session, isLoading, authMode, sessionExpiredNotice, clearExpiredNotice, signIn } =
    useAuth();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  if (!isLoading && session) {
    return <Redirect href="/(tabs)" />;
  }

  async function handleSubmit() {
    if (!email.trim() || !password) {
      setErrorMessage("Enter your email address and password.");
      return;
    }
    setSubmitting(true);
    setErrorMessage(null);
    clearExpiredNotice();
    try {
      await signIn({ email, password });
      router.replace("/(tabs)");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Sign-in failed.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <KeyboardAvoidingView
      style={styles.flex}
      behavior={Platform.OS === "ios" ? "padding" : undefined}
    >
      <ScrollView style={styles.screen} contentContainerStyle={styles.container}>
        <View style={styles.card}>
          <Text style={styles.title}>Sign in to NightShield</Text>
          <Text style={styles.muted}>
            Access your synchronized journeys, trusted contacts, SOS alerts, and live sharing.
          </Text>

          {authMode === "mock" && (
            <View style={styles.noticeBanner}>
              <Text style={styles.noticeText}>
                Local Demo Auth active: sign in with any valid email and a 10+ character password.
              </Text>
            </View>
          )}

          {sessionExpiredNotice && (
            <View style={styles.errorBanner} accessibilityRole="alert">
              <Text style={styles.errorBannerText}>{sessionExpiredNotice}</Text>
            </View>
          )}

          <View style={styles.field}>
            <Text style={styles.label}>Email address</Text>
            <TextInput
              style={styles.input}
              value={email}
              onChangeText={setEmail}
              placeholder="asha@example.com"
              placeholderTextColor={colors.textSecondary}
              autoCapitalize="none"
              autoComplete="email"
              keyboardType="email-address"
              editable={!submitting}
            />
          </View>

          <View style={styles.field}>
            <Text style={styles.label}>Password</Text>
            <TextInput
              style={styles.input}
              value={password}
              onChangeText={setPassword}
              placeholder="At least 10 characters"
              placeholderTextColor={colors.textSecondary}
              secureTextEntry
              autoComplete="password"
              editable={!submitting}
            />
          </View>

          {errorMessage && (
            <Text style={styles.errorText} accessibilityRole="alert">
              {errorMessage}
            </Text>
          )}

          <Pressable
            style={[styles.primaryButton, submitting && styles.buttonDisabled]}
            onPress={() => void handleSubmit()}
            disabled={submitting}
            accessibilityRole="button"
          >
            {submitting ? (
              <ActivityIndicator color={colors.textPrimary} />
            ) : (
              <Text style={styles.primaryButtonText}>Sign In</Text>
            )}
          </Pressable>

          <View style={styles.footerRow}>
            <Text style={styles.muted}>Need a NightShield account? </Text>
            <Link href="/sign-up" style={styles.link}>
              Sign up
            </Link>
          </View>
        </View>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1, backgroundColor: colors.bgPrimary },
  screen: { flex: 1, backgroundColor: colors.bgPrimary },
  container: { padding: spacing.md, paddingTop: spacing.lg },
  card: {
    backgroundColor: colors.bgSurface,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.md,
    padding: spacing.md,
    gap: spacing.md,
  },
  title: { color: colors.textPrimary, fontSize: 22, fontWeight: "700" },
  muted: { color: colors.textSecondary, fontSize: 14, lineHeight: 20 },
  noticeBanner: {
    backgroundColor: "rgba(56, 189, 248, 0.12)",
    borderColor: colors.accent,
    borderWidth: 1,
    borderRadius: radii.sm,
    padding: spacing.sm,
  },
  noticeText: { color: colors.accent, fontSize: 13, lineHeight: 18 },
  errorBanner: {
    backgroundColor: "rgba(248, 113, 113, 0.12)",
    borderColor: colors.danger,
    borderWidth: 1,
    borderRadius: radii.sm,
    padding: spacing.sm,
  },
  errorBannerText: { color: colors.danger, fontSize: 13, lineHeight: 18 },
  field: { gap: spacing.xs },
  label: { color: colors.textPrimary, fontSize: 14, fontWeight: "600" },
  input: {
    backgroundColor: colors.bgPrimary,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.sm,
    color: colors.textPrimary,
    paddingHorizontal: 12,
    paddingVertical: 11,
    fontSize: 15,
  },
  errorText: { color: colors.danger, fontSize: 14 },
  primaryButton: {
    backgroundColor: colors.accentStrong,
    borderColor: colors.accent,
    borderWidth: 1,
    borderRadius: radii.sm,
    paddingVertical: 13,
    alignItems: "center",
    minHeight: 48,
    justifyContent: "center",
  },
  buttonDisabled: { opacity: 0.6 },
  primaryButtonText: { color: colors.textPrimary, fontSize: 16, fontWeight: "700" },
  footerRow: { flexDirection: "row", flexWrap: "wrap", alignItems: "center" },
  link: { color: colors.accent, fontSize: 14, fontWeight: "700" },
});
