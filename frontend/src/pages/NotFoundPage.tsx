import { Link } from "react-router-dom";

export function NotFoundPage() {
  return (
    <section className="ns-card">
      <h1 style={{ marginTop: 0 }}>Page not found</h1>
      <p className="ns-muted">The page you requested does not exist in NightShield.</p>
      <Link to="/" className="ns-button">
        Return to Overview
      </Link>
    </section>
  );
}
