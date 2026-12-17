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
import { Link, router } from "expo-router";
import { useAuth } from "../../context/AuthContext";
import { colors, radii, spacing } from "../../theme/tokens";

export default function SignUpScreen() {
  const { authMode, signUp, confirmSignUp } = useAuth();

  const [step, setStep] = useState<"register" | "confirm">("register");
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [hint, setHint] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleRegister() {
    if (!displayName.trim() || !email.trim() || password.length < 10) {
      setErrorMessage("Enter display name, valid email, and password (10+ chars).");
      return;
    }
    setSubmitting(true);
    setErrorMessage(null);
    try {
      const result = await signUp({ displayName, email, password });
      if (result.userConfirmed) {
        router.replace("/sign-in");
        return;
      }
      setHint(result.deliveryHint ?? "Check your email for the 6-digit verification code.");
      setStep("confirm");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Registration failed.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleConfirm() {
    if (!code.trim()) {
      setErrorMessage("Enter the verification code.");
      return;
    }
    setSubmitting(true);
    setErrorMessage(null);
    try {
      await confirmSignUp(email, code);
      router.replace("/sign-in");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Verification failed.");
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
          <Text style={styles.title}>
            {step === "register" ? "Create NightShield Account" : "Confirm Verification Code"}
          </Text>

          {authMode === "mock" && (
            <Text style={styles.noticeText}>
              Local Demo Mode: verification uses code 123456.
            </Text>
          )}

          {step === "register" ? (
            <>
              <View style={styles.field}>
                <Text style={styles.label}>Display name</Text>
                <TextInput
                  style={styles.input}
                  value={displayName}
                  onChangeText={setDisplayName}
                  placeholder="Asha"
                  placeholderTextColor={colors.textSecondary}
                  editable={!submitting}
                />
              </View>

              <View style={styles.field}>
                <Text style={styles.label}>Email address</Text>
                <TextInput
                  style={styles.input}
                  value={email}
                  onChangeText={setEmail}
                  placeholder="asha@example.com"
                  placeholderTextColor={colors.textSecondary}
                  autoCapitalize="none"
                  keyboardType="email-address"
                  editable={!submitting}
                />
              </View>

              <View style={styles.field}>
                <Text style={styles.label}>Password (10+ characters)</Text>
                <TextInput
                  style={styles.input}
                  value={password}
                  onChangeText={setPassword}
                  placeholder="Choose a strong password"
                  placeholderTextColor={colors.textSecondary}
                  secureTextEntry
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
                onPress={() => void handleRegister()}
                disabled={submitting}
                accessibilityRole="button"
              >
                {submitting ? (
                  <ActivityIndicator color={colors.textPrimary} />
                ) : (
                  <Text style={styles.primaryButtonText}>Create Account</Text>
                )}
              </Pressable>
            </>
          ) : (
            <>
              {hint && <Text style={styles.muted}>{hint}</Text>}

              <View style={styles.field}>
                <Text style={styles.label}>Verification code</Text>
                <TextInput
                  style={styles.input}
                  value={code}
                  onChangeText={setCode}
                  placeholder="123456"
                  placeholderTextColor={colors.textSecondary}
                  keyboardType="number-pad"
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
                onPress={() => void handleConfirm()}
                disabled={submitting}
                accessibilityRole="button"
              >
                {submitting ? (
                  <ActivityIndicator color={colors.textPrimary} />
                ) : (
                  <Text style={styles.primaryButtonText}>Confirm Account</Text>
                )}
              </Pressable>
            </>
          )}

          <View style={styles.footerRow}>
            <Text style={styles.muted}>Already have an account? </Text>
            <Link href="/sign-in" style={styles.link}>
              Sign in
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
  noticeText: { color: colors.accent, fontSize: 13 },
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
