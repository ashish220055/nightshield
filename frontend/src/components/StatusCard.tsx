import { useQuery } from "@tanstack/react-query";
import { ApiError } from "../services/apiClient";
import { fetchReadyHealth } from "../services/healthService";

export function StatusCard() {
  const { data, isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ["health", "ready"],
    queryFn: fetchReadyHealth,
    retry: false,
  });

  return (
    <section className="ns-card" aria-labelledby="backend-status-heading">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "1rem" }}>
        <h2 id="backend-status-heading" style={{ margin: 0, fontSize: "1.125rem" }}>
          Backend Service Status
        </h2>
        <button
          type="button"
          className="ns-button"
          onClick={() => void refetch()}
          disabled={isFetching}
        >
          {isFetching ? "Checking..." : "Refresh"}
        </button>
      </div>

      {isLoading && (
        <p className="ns-muted" role="status">
          Checking backend readiness...
        </p>
      )}

      {isError && (
        <div style={{ marginTop: "0.9rem" }} role="alert">
          <span className="ns-badge ns-badge-danger">Unavailable</span>
          <p className="ns-muted" style={{ marginBottom: 0 }}>
            {error instanceof ApiError
              ? `${error.message} (${error.code})`
              : "Failed to check backend status."}
          </p>
        </div>
      )}

      {data && (
        <div style={{ marginTop: "0.9rem" }}>
          <span className={`ns-badge ${data.status === "ok" ? "ns-badge-ok" : "ns-badge-warn"}`}>
            {data.status === "ok" ? "Ready" : "Degraded"}
          </span>
          <p className="ns-muted" style={{ fontSize: "0.9rem", marginBottom: "0.75rem" }}>
            Service: <code>{data.service}</code> ({data.environment}) &middot; Checked{" "}
            {data.timestamp}
          </p>
          {data.checks.length === 0 ? (
            <p className="ns-muted">No dependency checks reported.</p>
          ) : (
            <ul className="ns-list">
              {data.checks.map((check) => (
                <li key={check.name}>
                  <strong>{check.name}</strong>: {check.status} —{" "}
                  <span className="ns-muted">{check.detail}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
