import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../app/authContextDef";

export function SignUpPage() {
  const { signUp, confirmSignUp, authMode } = useAuth();
  const navigate = useNavigate();

  const [step, setStep] = useState<"register" | "confirm">("register");
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [hint, setHint] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleRegister(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const result = await signUp({ email, password, displayName });
      if (result.userConfirmed) {
        navigate("/sign-in");
      } else {
        setHint(result.deliveryHint ?? "Check your email for the verification code.");
        setStep("confirm");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-up failed.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleConfirm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await confirmSignUp(email, code);
      navigate("/sign-in");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Verification failed.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="ns-card" style={{ maxWidth: "460px", margin: "1rem auto" }}>
      <span className="ns-badge ns-badge-warn">
        Auth Mode: {authMode === "cognito" ? "Amazon Cognito" : "Local Mock"}
      </span>
      <h1 style={{ marginTop: "0.75rem", marginBottom: "0.25rem" }}>
        {step === "register" ? "Create your NightShield account" : "Verify your email"}
      </h1>

      {step === "register" ? (
        <form className="ns-form" onSubmit={(e) => void handleRegister(e)}>
          <label className="ns-field">
            <span className="ns-label">Display Name</span>
            <input
              className="ns-input"
              type="text"
              required
              maxLength={100}
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              placeholder="Asha"
            />
          </label>

          <label className="ns-field">
            <span className="ns-label">Email</span>
            <input
              className="ns-input"
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
            />
          </label>

          <label className="ns-field">
            <span className="ns-label">Password</span>
            <input
              className="ns-input"
              type="password"
              required
              minLength={10}
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="At least 10 chars (upper, lower, digit, symbol)"
            />
          </label>

          {error && (
            <p className="ns-error-text" role="alert">
              {error}
            </p>
          )}

          <button type="submit" className="ns-button ns-button-primary" disabled={submitting}>
            {submitting ? "Creating account..." : "Create account"}
          </button>
        </form>
      ) : (
        <form className="ns-form" onSubmit={(e) => void handleConfirm(e)}>
          {hint && <p className="ns-muted">{hint}</p>}

          <label className="ns-field">
            <span className="ns-label">Verification Code</span>
            <input
              className="ns-input"
              type="text"
              required
              value={code}
              onChange={(e) => setCode(e.target.value)}
              placeholder="123456"
            />
          </label>

          {error && (
            <p className="ns-error-text" role="alert">
              {error}
            </p>
          )}

          <button type="submit" className="ns-button ns-button-primary" disabled={submitting}>
            {submitting ? "Verifying..." : "Verify email"}
          </button>
        </form>
      )}

      <p className="ns-muted" style={{ marginBottom: 0, marginTop: "1rem", fontSize: "0.9rem" }}>
        Already registered? <Link to="/sign-in">Sign in</Link>
      </p>
    </section>
  );
}
