import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import { JourneyStatusBadge } from "../components/JourneyStatusBadge";
import { ApiError } from "../services/apiClient";
import { fetchPublicShare } from "../services/shareService";

export function PublicSharePage() {
  const { token } = useParams<{ token: string }>();
  const shareToken = token ?? "";

  const shareQuery = useQuery({
    queryKey: ["public-share", shareToken],
    queryFn: () => fetchPublicShare(shareToken),
    enabled: Boolean(shareToken),
    retry: false,
    refetchInterval: 15_000,
  });

  const data = shareQuery.data;

  return (
    <div className="ns-grid" style={{ maxWidth: "42rem", margin: "0 auto", gap: "1.25rem" }}>
      <section className="ns-card" aria-labelledby="public-share-heading">
        <p className="ns-muted" style={{ marginTop: 0, fontSize: "0.85rem", fontWeight: 600 }}>
          NightShield Shared Journey View
        </p>

        {shareQuery.isLoading && (
          <p className="ns-muted" role="status">
            Loading shared journey status...
          </p>
        )}

        {shareQuery.isError && (
          <div role="alert">
            <h1 id="public-share-heading" style={{ marginTop: "0.25rem", fontSize: "1.35rem" }}>
              Share Link Unavailable
            </h1>
            <p className="ns-error-text" style={{ marginBottom: 0 }}>
              {shareQuery.error instanceof ApiError && shareQuery.error.status === 404
                ? "This tracking link has expired, been revoked by the traveller, or does not exist."
                : "Unable to load this tracking link right now. Please try refreshing."}
            </p>
          </div>
        )}

        {data && (
          <>
            <div style={{ display: "flex", alignItems: "center", gap: "0.75rem", flexWrap: "wrap" }}>
              <JourneyStatusBadge status={data.status} />
              <span className="ns-muted" style={{ fontSize: "0.85rem" }}>
                Updated {data.last_updated_at}
              </span>
            </div>

            <h1 id="public-share-heading" style={{ marginTop: "0.75rem", marginBottom: "0.35rem" }}>
              {data.destination_label ? `Journey to ${data.destination_label}` : "Active Safety Journey"}
            </h1>

            <p style={{ marginTop: 0, lineHeight: 1.5 }}>{data.status_message}</p>

            <dl
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fit, minmax(12rem, 1fr))",
                gap: "0.75rem",
                margin: "1rem 0 0",
              }}
            >
              <div>
                <dt className="ns-muted" style={{ fontSize: "0.8rem" }}>
                  Expected Arrival
                </dt>
                <dd style={{ margin: "0.2rem 0 0", fontWeight: 600 }}>{data.expected_arrival_at}</dd>
              </div>
              {data.next_checkin_due_at && (
                <div>
                  <dt className="ns-muted" style={{ fontSize: "0.8rem" }}>
                    Next Check-In Due
                  </dt>
                  <dd style={{ margin: "0.2rem 0 0", fontWeight: 600 }}>
                    {data.next_checkin_due_at}
                  </dd>
                </div>
              )}
              {data.started_at && (
                <div>
                  <dt className="ns-muted" style={{ fontSize: "0.8rem" }}>
                    Journey Started
                  </dt>
                  <dd style={{ margin: "0.2rem 0 0", fontWeight: 600 }}>{data.started_at}</dd>
                </div>
              )}
            </dl>
          </>
        )}
      </section>

      {data && (
        <section className="ns-card" aria-labelledby="public-location-heading">
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              gap: "0.75rem",
              flexWrap: "wrap",
            }}
          >
            <h2 id="public-location-heading" style={{ margin: 0, fontSize: "1.125rem" }}>
              Shared Location
            </h2>
            {data.location && (
              <span
                className={`ns-badge ${data.location.is_stale ? "ns-badge-warn" : "ns-badge-ok"}`}
              >
                {data.location.is_stale ? "Stale (>3m old)" : "Live"}
              </span>
            )}
          </div>

          {!data.location ? (
            <p className="ns-muted" style={{ marginBottom: 0 }}>
              Live location is not included on this link or location sharing has been disabled.
            </p>
          ) : (
            <div style={{ marginTop: "0.75rem" }}>
              <p style={{ margin: "0 0 0.4rem", fontFamily: "monospace", fontSize: "0.95rem" }}>
                {data.location.latitude.toFixed(5)}, {data.location.longitude.toFixed(5)} (accuracy{" "}
                &plusmn;{Math.round(data.location.accuracy_meters)}m)
              </p>
              <p className="ns-muted" style={{ margin: "0 0 0.75rem", fontSize: "0.85rem" }}>
                Recorded: {data.location.recorded_at} &middot; Received: {data.location.received_at}
              </p>
              <a
                href={`https://www.openstreetmap.org/?mlat=${data.location.latitude}&mlon=${data.location.longitude}#map=16/${data.location.latitude}/${data.location.longitude}`}
                target="_blank"
                rel="noopener noreferrer"
                className="ns-button"
              >
                Open Coordinates on Map
              </a>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
