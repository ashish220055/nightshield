import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { useAuth } from "../app/authContextDef";
import { CheckInCountdown } from "../components/CheckInCountdown";
import { JourneyStatusBadge } from "../components/JourneyStatusBadge";
import { ApiError } from "../services/apiClient";
import {
  cancelJourney,
  confirmCheckIn,
  fetchMockNotifications,
  getJourney,
  listJourneyEvents,
  listJourneyNotifications,
  markSafeArrival,
  startJourney,
} from "../services/journeyService";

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

  const actionMutation = useMutation({
    mutationFn: (action: "start" | "checkin" | "safe" | "cancel") => {
      if (action === "start") return startJourney(token, journeyId);
      if (action === "checkin") {
        return confirmCheckIn(token, journeyId, journey?.current_checkin?.checkin_id);
      }
      if (action === "safe") return markSafeArrival(token, journeyId);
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
  const mockMessages = (mockNotificationsQuery.data?.items ?? []).filter(
    (msg) => msg.journey_id === journeyId,
  );
  const isNonTerminal =
    journey?.status === "ACTIVE" ||
    journey?.status === "OVERDUE" ||
    journey?.status === "ESCALATING";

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
                  onClick={() => actionMutation.mutate("cancel")}
                >
                  Cancel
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
