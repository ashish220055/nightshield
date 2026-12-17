import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { useAuth } from "../app/authContextDef";
import { ApiError } from "../services/apiClient";
import { fetchMe } from "../services/userService";

export function AccountPage() {
  const { session, signOut } = useAuth();
  const token = session?.idToken ?? "";

  const { data, isLoading, isError, error } = useQuery({
    queryKey: ["me", session?.userId],
    queryFn: () => fetchMe(token),
    enabled: Boolean(token),
    retry: false,
  });

  useEffect(() => {
    if (error instanceof ApiError && error.status === 401) {
      void signOut();
    }
  }, [error, signOut]);

  return (
    <section className="ns-card" aria-labelledby="account-heading">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "1rem" }}>
        <div>
          <span className="ns-badge ns-badge-ok">Authenticated</span>
          <h1 id="account-heading" style={{ marginTop: "0.6rem", marginBottom: "0.25rem" }}>
            Traveller Account
          </h1>
        </div>
        <button type="button" className="ns-button" onClick={() => void signOut()}>
          Sign out
        </button>
      </div>

      {isLoading && (
        <p className="ns-muted" role="status">
          Loading profile from /api/v1/me...
        </p>
      )}

      {isError && (
        <p className="ns-error-text" role="alert">
          {error instanceof ApiError ? `${error.message} (${error.code})` : "Failed to load profile."}
        </p>
      )}

      {data && (
        <dl className="ns-grid" style={{ marginTop: "1rem", gap: "0.6rem" }}>
          <div>
            <dt className="ns-muted">Display Name</dt>
            <dd style={{ margin: 0, fontWeight: 600 }}>{data.display_name}</dd>
          </div>
          <div>
            <dt className="ns-muted">Email</dt>
            <dd style={{ margin: 0 }}>{data.email ?? "Not provided"}</dd>
          </div>
          <div>
            <dt className="ns-muted">Timezone</dt>
            <dd style={{ margin: 0 }}>{data.timezone}</dd>
          </div>
          <div>
            <dt className="ns-muted">Subject ID</dt>
            <dd style={{ margin: 0 }}>
              <code>{data.user_id}</code>
            </dd>
          </div>
          <div>
            <dt className="ns-muted">Active Journey</dt>
            <dd style={{ margin: 0 }}>{data.active_journey_id ?? "None"}</dd>
          </div>
        </dl>
      )}
    </section>
  );
}
