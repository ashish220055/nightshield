import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../app/authContextDef";

export function SignInPage() {
  const { signIn, authMode } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const redirectTarget = (location.state as { from?: string } | null)?.from ?? "/account";

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await signIn({ email, password });
      navigate(redirectTarget, { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to sign in.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="ns-card" style={{ maxWidth: "460px", margin: "1rem auto" }}>
      <span className="ns-badge ns-badge-warn">
        Auth Mode: {authMode === "cognito" ? "Amazon Cognito" : "Local Mock"}
      </span>
      <h1 style={{ marginTop: "0.75rem", marginBottom: "0.25rem" }}>Sign in to NightShield</h1>
      <p className="ns-muted" style={{ marginTop: 0 }}>
        Access your protected traveller profile and safety setup.
      </p>

      <form className="ns-form" onSubmit={(e) => void handleSubmit(e)}>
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
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Minimum 10 characters"
          />
        </label>

        {error && (
          <p className="ns-error-text" role="alert">
            {error}
          </p>
        )}

        <button type="submit" className="ns-button ns-button-primary" disabled={submitting}>
          {submitting ? "Signing in..." : "Sign in"}
        </button>
      </form>

      <p className="ns-muted" style={{ marginBottom: 0, marginTop: "1rem", fontSize: "0.9rem" }}>
        New to NightShield? <Link to="/sign-up">Create an account</Link>
      </p>
    </section>
  );
}
