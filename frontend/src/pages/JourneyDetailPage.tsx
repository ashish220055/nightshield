import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { useAuth } from "../app/authContextDef";
import { CheckInCountdown } from "../components/CheckInCountdown";
import { JourneyStatusBadge } from "../components/JourneyStatusBadge";
import { RiskIndicatorCard } from "../components/RiskIndicatorCard";
import { SosConfirmDialog } from "../components/SosConfirmDialog";
import { useJourneyLocation } from "../hooks/useJourneyLocation";
import { ApiError } from "../services/apiClient";
import {
  cancelJourney,
  confirmCheckIn,
  fetchMockNotifications,
  generateIdempotencyKey,
  getJourney,
  listJourneyEvents,
  listJourneyNotifications,
  markSafeArrival,
  startJourney,
  triggerSos,
  updateLocationConsent,
} from "../services/journeyService";
import { createShare, listShares, revokeShare } from "../services/shareService";
import type { CreateShareResponse } from "../types/api";

export function JourneyDetailPage() {
  const { id } = useParams<{ id: string }>();
  const journeyId = id ?? "";
  const { session, authMode } = useAuth();
  const queryClient = useQueryClient();
  const token = session?.idToken ?? "";

  const journeyQuery = useQuery({
    queryKey: ["journey", journeyId],
    queryFn: () => getJourney(token, journeyId),
    enabled: Boolean(token && journeyId),
  });

  const eventsQuery = useQuery({
    queryKey: ["journey-events", journeyId],
    queryFn: () => listJourneyEvents(token, journeyId),
    enabled: Boolean(token && journeyId),
  });

  const notificationsQuery = useQuery({
    queryKey: ["journey-notifications", journeyId],
    queryFn: () => listJourneyNotifications(token, journeyId),
    enabled: Boolean(token && journeyId),
  });

  const mockNotificationsQuery = useQuery({
    queryKey: ["mock-notifications", journeyId],
    queryFn: fetchMockNotifications,
    enabled: authMode === "mock" && Boolean(token && journeyId),
  });

  const sharesQuery = useQuery({
    queryKey: ["journey-shares", journeyId],
    queryFn: () => listShares(token, journeyId),
    enabled: Boolean(token && journeyId),
  });

  const [shareDurationSeconds, setShareDurationSeconds] = useState(3600);
  const [shareIncludeLocation, setShareIncludeLocation] = useState(false);
  const [shareIncludeDestination, setShareIncludeDestination] = useState(true);
  const [latestCreatedShare, setLatestCreatedShare] = useState<CreateShareResponse | null>(null);
  const [copyFeedback, setCopyFeedback] = useState<string | null>(null);
  const [sosDialogOpen, setSosDialogOpen] = useState(false);
  const [sosIdemKey, setSosIdemKey] = useState(generateIdempotencyKey);

  const actionMutation = useMutation({
    mutationFn: (action: "start" | "checkin" | "safe" | "cancel" | "false-alarm") => {
      if (action === "start") return startJourney(token, journeyId);
      if (action === "checkin") {
        return confirmCheckIn(token, journeyId, journey?.current_checkin?.checkin_id);
      }
      if (action === "safe") return markSafeArrival(token, journeyId);
      if (action === "false-alarm") {
        return cancelJourney(token, journeyId, "False alarm - traveller confirmed safe");
      }
      return cancelJourney(token, journeyId);
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["journey", journeyId] });
      void queryClient.invalidateQueries({ queryKey: ["journey-events", journeyId] });
      void queryClient.invalidateQueries({ queryKey: ["journey-notifications", journeyId] });
      void queryClient.invalidateQueries({ queryKey: ["mock-notifications", journeyId] });
      void queryClient.invalidateQueries({ queryKey: ["journeys", session?.userId] });
    },
  });

  const journey = journeyQuery.data;
  const events = eventsQuery.data?.items ?? [];
  const notifications = notificationsQuery.data?.items ?? [];
  const shares = sharesQuery.data?.items ?? [];
  const mockMessages = (mockNotificationsQuery.data?.items ?? []).filter(
    (msg) => msg.journey_id === journeyId,
  );
  const isNonTerminal =
    journey?.status === "ACTIVE" ||
    journey?.status === "OVERDUE" ||
    journey?.status === "ESCALATING";
  const isActiveOrDraft = isNonTerminal || journey?.status === "DRAFT";

  const consentMutation = useMutation({
    mutationFn: (enabled: boolean) => updateLocationConsent(token, journeyId, enabled),
    onSuccess: (updated) => {
      if (!updated.location_sharing_enabled) {
        setShareIncludeLocation(false);
      }
      void queryClient.invalidateQueries({ queryKey: ["journey", journeyId] });
      void queryClient.invalidateQueries({ queryKey: ["journey-events", journeyId] });
      void queryClient.invalidateQueries({ queryKey: ["journeys", session?.userId] });
    },
  });

  const createShareMutation = useMutation({
    mutationFn: () =>
      createShare(token, journeyId, {
        expires_in_seconds: shareDurationSeconds,
        include_location: Boolean(journey?.location_sharing_enabled && shareIncludeLocation),
        include_destination: shareIncludeDestination,
      }),
    onSuccess: (created) => {
      setLatestCreatedShare(created);
      setCopyFeedback(null);
      void queryClient.invalidateQueries({ queryKey: ["journey-shares", journeyId] });
      void queryClient.invalidateQueries({ queryKey: ["journey-events", journeyId] });
    },
  });

  const revokeShareMutation = useMutation({
    mutationFn: (shareId: string) => revokeShare(token, journeyId, shareId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["journey-shares", journeyId] });
      void queryClient.invalidateQueries({ queryKey: ["journey-events", journeyId] });
    },
  });

  const sosMutation = useMutation({
    mutationFn: (note: string) =>
      triggerSos(token, journeyId, { confirmed: true, note: note || undefined }, sosIdemKey),
    onSuccess: () => {
      setSosDialogOpen(false);
      setSosIdemKey(generateIdempotencyKey());
      void queryClient.invalidateQueries({ queryKey: ["journey", journeyId] });
      void queryClient.invalidateQueries({ queryKey: ["journey-events", journeyId] });
      void queryClient.invalidateQueries({ queryKey: ["journey-notifications", journeyId] });
      void queryClient.invalidateQueries({ queryKey: ["mock-notifications", journeyId] });
      void queryClient.invalidateQueries({ queryKey: ["journeys", session?.userId] });
    },
  });

  const locationState = useJourneyLocation({
    token,
    journeyId,
    consentEnabled: Boolean(journey?.location_sharing_enabled),
    isActive: Boolean(isNonTerminal),
    onUploaded: () => {
      void queryClient.invalidateQueries({ queryKey: ["journey", journeyId] });
    },
  });

  const handleCreateShare = (event: FormEvent) => {
    event.preventDefault();
    createShareMutation.mutate();
  };

  const handleCopyShareUrl = async () => {
    if (!latestCreatedShare) return;
    const shareUrl = `${window.location.origin}${latestCreatedShare.share_path}`;
    if (navigator.clipboard?.writeText) {
      try {
        await navigator.clipboard.writeText(shareUrl);
        setCopyFeedback("Copied tracking URL to clipboard.");
        return;
      } catch {
        setCopyFeedback("Copy unavailable; copy the URL manually below.");
        return;
      }
    }
    setCopyFeedback("Copy unavailable; copy the URL manually below.");
  };

  return (
    <div className="ns-grid" style={{ gap: "1.25rem" }}>
      <div>
        <Link to="/journeys" className="ns-button">
          &larr; Back to Journeys
        </Link>
      </div>

      {journeyQuery.isLoading && (
        <section className="ns-card">
          <p className="ns-muted" role="status">
            Loading journey details...
          </p>
        </section>
      )}

      {journeyQuery.isError && (
        <section className="ns-card">
          <p className="ns-error-text" role="alert">
            {journeyQuery.error instanceof ApiError
              ? journeyQuery.error.message
              : "Failed to load journey."}
          </p>
        </section>
      )}

      {journey && (
        <section className="ns-card" aria-labelledby="journey-detail-heading">
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              gap: "1rem",
              flexWrap: "wrap",
            }}
          >
            <div>
              <JourneyStatusBadge status={journey.status} />
              <h1 id="journey-detail-heading" style={{ marginTop: "0.6rem", marginBottom: "0.25rem" }}>
                {journey.destination_label}
              </h1>
              <p className="ns-muted" style={{ margin: 0 }}>
                Version {journey.version} &middot; Trusted contacts: {journey.contact_ids.length}
              </p>
            </div>

            <div style={{ display: "flex", gap: "0.6rem", flexWrap: "wrap" }}>
              {journey.status === "DRAFT" && (
                <button
                  type="button"
                  className="ns-button ns-button-primary"
                  disabled={actionMutation.isPending}
                  onClick={() => actionMutation.mutate("start")}
                >
                  Start Journey
                </button>
              )}
              {isNonTerminal && (
                <button
                  type="button"
                  className="ns-button ns-button-primary"
                  disabled={actionMutation.isPending}
                  onClick={() => actionMutation.mutate("checkin")}
                >
                  Confirm Check-In
                </button>
              )}
              {isNonTerminal && (
                <button
                  type="button"
                  className="ns-button"
                  disabled={actionMutation.isPending}
                  onClick={() => actionMutation.mutate("safe")}
                >
                  Mark Safe Arrival
                </button>
              )}
              {(journey.status === "DRAFT" || isNonTerminal) && (
                <button
                  type="button"
                  className="ns-button"
                  disabled={actionMutation.isPending}
                  onClick={() =>
                    actionMutation.mutate(
                      journey.status === "ESCALATING" ? "false-alarm" : "cancel",
                    )
                  }
                >
                  {journey.status === "ESCALATING" ? "Cancel False Alarm" : "Cancel"}
                </button>
              )}
              {(journey.status === "ACTIVE" || journey.status === "OVERDUE") && (
                <button
                  type="button"
                  className="ns-button ns-button-danger"
                  disabled={actionMutation.isPending}
                  onClick={() => {
                    setSosIdemKey(generateIdempotencyKey());
                    sosMutation.reset();
                    setSosDialogOpen(true);
                  }}
                >
                  Trigger SOS
                </button>
              )}
            </div>
          </div>

          {isNonTerminal && (
            <CheckInCountdown
              dueAtIso={journey.next_checkin_due_at}
              status={journey.status}
              currentCheckIn={journey.current_checkin}
            />
          )}

          {actionMutation.isError && (
            <p className="ns-error-text" role="alert" style={{ marginTop: "0.75rem" }}>
              {actionMutation.error instanceof ApiError
                ? actionMutation.error.message
                : "Action failed."}
            </p>
          )}
        </section>
      )}

      {journey && (
        <RiskIndicatorCard journey={journey} isLocationStale={locationState.isStale} />
      )}

      {journey && (
        <SosConfirmDialog
          isOpen={sosDialogOpen}
          isSubmitting={sosMutation.isPending}
          errorMessage={
            sosMutation.isError
              ? sosMutation.error instanceof ApiError
                ? sosMutation.error.message
                : "Failed to trigger SOS."
              : null
          }
          destinationLabel={journey.destination_label}
          contactCount={journey.contact_ids.length}
          onConfirm={(note) => sosMutation.mutate(note)}
          onClose={() => setSosDialogOpen(false)}
        />
      )}

      {journey && (
        <section className="ns-card" aria-labelledby="location-consent-heading">
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              gap: "1rem",
              flexWrap: "wrap",
            }}
          >
            <div>
              <h2
                id="location-consent-heading"
                style={{ marginTop: 0, marginBottom: "0.25rem", fontSize: "1.125rem" }}
              >
                Location Sharing &amp; Privacy
              </h2>
              <p className="ns-muted" style={{ margin: 0, fontSize: "0.9rem" }}>
                Consent:{" "}
                <strong>{journey.location_sharing_enabled ? "Enabled (Opt-In)" : "Disabled"}</strong>{" "}
                &middot; Points expire after 24 hours and are foreground-only.
              </p>
            </div>
            {isActiveOrDraft && (
              <button
                type="button"
                className="ns-button"
                disabled={consentMutation.isPending}
                onClick={() => consentMutation.mutate(!journey.location_sharing_enabled)}
              >
                {journey.location_sharing_enabled
                  ? "Disable Location Sharing"
                  : "Enable Location Sharing"}
              </button>
            )}
          </div>

          {consentMutation.isError && (
            <p className="ns-error-text" role="alert" style={{ marginTop: "0.6rem" }}>
              {consentMutation.error instanceof ApiError
                ? consentMutation.error.message
                : "Failed to update location consent."}
            </p>
          )}

          {isNonTerminal && journey.location_sharing_enabled && (
            <div style={{ marginTop: "0.9rem", display: "grid", gap: "0.6rem" }}>
              <div style={{ display: "flex", gap: "0.6rem", flexWrap: "wrap" }}>
                <button
                  type="button"
                  className="ns-button ns-button-primary"
                  disabled={locationState.status === "requesting"}
                  onClick={() => void locationState.shareCurrentLocation()}
                >
                  {locationState.status === "requesting"
                    ? "Locating..."
                    : "Share Current Location"}
                </button>
                <button
                  type="button"
                  className="ns-button"
                  onClick={locationState.toggleAutoSharing}
                >
                  {locationState.autoSharing ? "Stop Auto-Share" : "Start Auto-Share (20s)"}
                </button>
              </div>

              {locationState.lastReading && (
                <p className="ns-muted" style={{ margin: 0, fontSize: "0.85rem" }}>
                  Last shared: {locationState.lastReading.latitude.toFixed(5)},{" "}
                  {locationState.lastReading.longitude.toFixed(5)} (&plusmn;
                  {Math.round(locationState.lastReading.accuracyMeters)}m) &middot;{" "}
                  {locationState.isStale ? "Stale (>3m)" : "Fresh"}
                </p>
              )}

              {locationState.errorMessage && (
                <p className="ns-error-text" role="alert" style={{ margin: 0 }}>
                  {locationState.errorMessage}
                </p>
              )}
            </div>
          )}
        </section>
      )}

      {journey && (
        <section className="ns-card" aria-labelledby="temporary-shares-heading">
          <h2 id="temporary-shares-heading" style={{ marginTop: 0, fontSize: "1.125rem" }}>
            Temporary Tracking Share Links ({shares.length})
          </h2>
          <p className="ns-muted" style={{ marginTop: 0, fontSize: "0.9rem" }}>
            Links use 256-bit tokens hashed before storage and show only status, timing, and
            explicitly permitted destination/location fields.
          </p>

          {isActiveOrDraft && (
            <form
              onSubmit={handleCreateShare}
              style={{
                display: "flex",
                gap: "0.75rem",
                flexWrap: "wrap",
                alignItems: "center",
                marginBottom: "1rem",
              }}
            >
              <label style={{ display: "inline-flex", gap: "0.4rem", alignItems: "center" }}>
                <span>Expires in</span>
                <select
                  className="ns-input"
                  style={{ width: "auto" }}
                  value={shareDurationSeconds}
                  onChange={(e) => setShareDurationSeconds(Number(e.target.value))}
                >
                  <option value={1800}>30 minutes</option>
                  <option value={3600}>1 hour</option>
                  <option value={14400}>4 hours</option>
                  <option value={86400}>24 hours</option>
                </select>
              </label>

              <label style={{ display: "inline-flex", gap: "0.35rem", alignItems: "center" }}>
                <input
                  type="checkbox"
                  checked={shareIncludeDestination}
                  onChange={(e) => setShareIncludeDestination(e.target.checked)}
                />
                <span>Include destination</span>
              </label>

              <label style={{ display: "inline-flex", gap: "0.35rem", alignItems: "center" }}>
                <input
                  type="checkbox"
                  disabled={!journey.location_sharing_enabled}
                  checked={journey.location_sharing_enabled && shareIncludeLocation}
                  onChange={(e) => setShareIncludeLocation(e.target.checked)}
                />
                <span>Include live location</span>
              </label>

              <button
                type="submit"
                className="ns-button ns-button-primary"
                disabled={createShareMutation.isPending}
              >
                {createShareMutation.isPending ? "Creating..." : "Create Share Link"}
              </button>
            </form>
          )}

          {createShareMutation.isError && (
            <p className="ns-error-text" role="alert">
              {createShareMutation.error instanceof ApiError
                ? createShareMutation.error.message
                : "Failed to create share link."}
            </p>
          )}

          {latestCreatedShare && (
            <div
              style={{
                padding: "0.75rem 1rem",
                marginBottom: "1rem",
                borderRadius: "var(--ns-radius-sm)",
                border: "1px solid var(--ns-border)",
                backgroundColor: "var(--ns-bg-primary)",
              }}
            >
              <strong>One-Time Tracking Link Created</strong>
              <p style={{ margin: "0.35rem 0", fontFamily: "monospace", wordBreak: "break-all" }}>
                {`${window.location.origin}${latestCreatedShare.share_path}`}
              </p>
              <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
                <button
                  type="button"
                  className="ns-button"
                  onClick={() => void handleCopyShareUrl()}
                >
                  Copy Link
                </button>
                <Link to={latestCreatedShare.share_path} className="ns-button">
                  Open Public View
                </Link>
              </div>
              {copyFeedback && (
                <p className="ns-muted" style={{ marginBottom: 0, fontSize: "0.85rem" }}>
                  {copyFeedback}
                </p>
              )}
            </div>
          )}

          {shares.length === 0 ? (
            <p className="ns-muted" style={{ marginBottom: 0 }}>
              No share links created for this journey.
            </p>
          ) : (
            <ul className="ns-list">
              {shares.map((item) => (
                <li
                  key={item.share_id}
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: "0.75rem",
                    flexWrap: "wrap",
                  }}
                >
                  <div>
                    <span className={`ns-badge ${item.revoked ? "ns-badge-danger" : "ns-badge-ok"}`}>
                      {item.revoked ? "REVOKED" : "ACTIVE"}
                    </span>{" "}
                    <span style={{ fontSize: "0.9rem" }}>
                      {item.permissions.include_location ? "Location + Status" : "Status Only"} &middot;
                      Expires {item.expires_at}
                    </span>
                    {item.last_accessed_at && (
                      <div className="ns-muted" style={{ fontSize: "0.8rem" }}>
                        Last viewed: {item.last_accessed_at}
                      </div>
                    )}
                  </div>
                  {!item.revoked && (
                    <button
                      type="button"
                      className="ns-button"
                      disabled={revokeShareMutation.isPending}
                      onClick={() => revokeShareMutation.mutate(item.share_id)}
                    >
                      Revoke
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      <section className="ns-card" aria-labelledby="journey-timeline-heading">
        <h2 id="journey-timeline-heading" style={{ marginTop: 0, fontSize: "1.125rem" }}>
          Journey Timeline
        </h2>

        {eventsQuery.isLoading && <p className="ns-muted">Loading events...</p>}

        {!eventsQuery.isLoading && events.length === 0 && (
          <p className="ns-muted">No timeline events recorded.</p>
        )}

        {events.length > 0 && (
          <ul className="ns-list">
            {events.map((event) => (
              <li key={event.event_id}>
                <strong>{event.event_type}</strong> — {event.summary}{" "}
                <span className="ns-muted">({event.occurred_at})</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="ns-card" aria-labelledby="notification-history-heading">
        <h2 id="notification-history-heading" style={{ marginTop: 0, fontSize: "1.125rem" }}>
          Contact Notification History ({notifications.length})
        </h2>

        {notificationsQuery.isLoading && <p className="ns-muted">Loading notifications...</p>}

        {!notificationsQuery.isLoading && notifications.length === 0 && (
          <p className="ns-muted">No escalation or alert notifications queued for this journey.</p>
        )}

        {notifications.length > 0 && (
          <ul className="ns-list">
            {notifications.map((item) => (
              <li key={item.notification_id}>
                <span
                  className={`ns-badge ${
                    item.status === "SENT"
                      ? "ns-badge-ok"
                      : item.status === "FAILED"
                        ? "ns-badge-danger"
                        : "ns-badge-warn"
                  }`}
                >
                  {item.status}
                </span>{" "}
                <strong>{item.template_key}</strong> ({item.channel}, attempts:{" "}
                {item.attempt_count})
                {item.last_error_code && (
                  <span className="ns-error-text"> — {item.last_error_code}</span>
                )}
              </li>
            ))}
          </ul>
        )}

        {authMode === "mock" && mockMessages.length > 0 && (
          <div
            style={{
              marginTop: "1rem",
              padding: "0.75rem 1rem",
              borderRadius: "var(--ns-radius-sm)",
              border: "1px solid var(--ns-border)",
              backgroundColor: "var(--ns-bg-primary)",
            }}
          >
            <strong>Demo Mode Rendered Messages (No Real SMS Sent)</strong>
            <ul className="ns-list">
              {mockMessages.map((msg) => (
                <li key={msg.notification_id}>
                  <code>{msg.channel}</code>: {msg.message_text}
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>
    </div>
  );
}
