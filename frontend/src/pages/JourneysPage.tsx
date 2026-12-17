import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useAuth } from "../app/authContextDef";
import { CheckInCountdown } from "../components/CheckInCountdown";
import { JourneyStatusBadge } from "../components/JourneyStatusBadge";
import { RiskIndicatorCard } from "../components/RiskIndicatorCard";
import { SosConfirmDialog } from "../components/SosConfirmDialog";
import { ApiError } from "../services/apiClient";
import { listContacts } from "../services/contactService";
import {
  cancelJourney,
  confirmCheckIn,
  createJourney,
  generateIdempotencyKey,
  listJourneys,
  markSafeArrival,
  simulateLocalDeadline,
  simulateLocalEscalation,
  startJourney,
  triggerSos,
} from "../services/journeyService";

function defaultArrivalLocalInput(): string {
  const future = new Date(Date.now() + 60 * 60 * 1000);
  const offsetMinutes = future.getTimezoneOffset();
  const local = new Date(future.getTime() - offsetMinutes * 60 * 1000);
  return local.toISOString().slice(0, 16);
}

export function JourneysPage() {
  const { session, authMode } = useAuth();
  const queryClient = useQueryClient();
  const token = session?.idToken ?? "";

  const [originLabel, setOriginLabel] = useState("");
  const [destinationLabel, setDestinationLabel] = useState("");
  const [arrivalLocal, setArrivalLocal] = useState(defaultArrivalLocalInput);
  const [intervalMinutes, setIntervalMinutes] = useState(15);
  const [graceMinutes, setGraceMinutes] = useState(3);
  const [selectedContactIds, setSelectedContactIds] = useState<string[]>([]);
  const [locationSharingEnabled, setLocationSharingEnabled] = useState(false);
  const [startImmediately, setStartImmediately] = useState(true);
  const [formError, setFormError] = useState<string | null>(null);
  const [submitIdemKey, setSubmitIdemKey] = useState(generateIdempotencyKey);
  const [sosDialogOpen, setSosDialogOpen] = useState(false);
  const [sosIdemKey, setSosIdemKey] = useState(generateIdempotencyKey);

  const journeysQuery = useQuery({
    queryKey: ["journeys", session?.userId],
    queryFn: () => listJourneys(token),
    enabled: Boolean(token),
  });

  const contactsQuery = useQuery({
    queryKey: ["contacts", session?.userId],
    queryFn: () => listContacts(token),
    enabled: Boolean(token),
  });

  const verifiedContacts = (contactsQuery.data?.items ?? []).filter(
    (c) => c.verification_status === "VERIFIED",
  );

  const invalidateAll = () => {
    void queryClient.invalidateQueries({ queryKey: ["journeys", session?.userId] });
    void queryClient.invalidateQueries({ queryKey: ["me", session?.userId] });
  };

  const createMutation = useMutation({
    mutationFn: () => {
      const arrivalIso = new Date(arrivalLocal).toISOString();
      return createJourney(
        token,
        {
          origin_label: originLabel.trim() || null,
          destination_label: destinationLabel.trim(),
          expected_arrival_at: arrivalIso,
          checkin_interval_seconds: intervalMinutes * 60,
          grace_period_seconds: graceMinutes * 60,
          contact_ids: selectedContactIds,
          location_sharing_enabled: locationSharingEnabled,
          start_immediately: startImmediately,
        },
        submitIdemKey,
      );
    },
    onSuccess: () => {
      setOriginLabel("");
      setDestinationLabel("");
      setArrivalLocal(defaultArrivalLocalInput());
      setSelectedContactIds([]);
      setLocationSharingEnabled(false);
      setFormError(null);
      setSubmitIdemKey(generateIdempotencyKey());
      invalidateAll();
    },
    onError: (err) => {
      setFormError(err instanceof Error ? err.message : "Failed to create journey.");
    },
  });

  const actionMutation = useMutation({
    mutationFn: async ({
      action,
      journeyId,
      checkinId,
    }: {
      action:
        | "start"
        | "checkin"
        | "safe"
        | "cancel"
        | "false-alarm"
        | "simulate-deadline"
        | "simulate-escalation";
      journeyId: string;
      checkinId?: string;
    }) => {
      if (action === "start") return startJourney(token, journeyId);
      if (action === "checkin") return confirmCheckIn(token, journeyId, checkinId);
      if (action === "safe") return markSafeArrival(token, journeyId);
      if (action === "false-alarm") {
        return cancelJourney(token, journeyId, "False alarm - traveller confirmed safe");
      }
      if (action === "simulate-deadline") return simulateLocalDeadline(token, journeyId);
      if (action === "simulate-escalation") return simulateLocalEscalation(token, journeyId);
      return cancelJourney(token, journeyId);
    },
    onSuccess: () => invalidateAll(),
  });

  const sosMutation = useMutation({
    mutationFn: ({ journeyId, note }: { journeyId: string; note: string }) =>
      triggerSos(
        token,
        journeyId,
        { confirmed: true, note: note || undefined },
        sosIdemKey,
      ),
    onSuccess: () => {
      setSosDialogOpen(false);
      setSosIdemKey(generateIdempotencyKey());
      invalidateAll();
    },
  });

  function toggleContact(contactId: string) {
    setSubmitIdemKey(generateIdempotencyKey());
    setSelectedContactIds((prev) =>
      prev.includes(contactId) ? prev.filter((id) => id !== contactId) : [...prev, contactId],
    );
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (selectedContactIds.length === 0) {
      setFormError("Select at least one verified trusted contact.");
      return;
    }
    const parsedArrival = new Date(arrivalLocal);
    if (Number.isNaN(parsedArrival.getTime()) || parsedArrival.getTime() <= Date.now()) {
      setFormError("Expected arrival time must be in the future.");
      return;
    }
    setFormError(null);
    createMutation.mutate();
  }

  const journeys = journeysQuery.data?.items ?? [];
  const activeJourney = journeys.find(
    (j) => j.status === "ACTIVE" || j.status === "OVERDUE" || j.status === "ESCALATING",
  );

  return (
    <div className="ns-grid" style={{ gap: "1.25rem" }}>
      {activeJourney && (
        <section className="ns-card" aria-labelledby="active-journey-heading">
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
              <JourneyStatusBadge status={activeJourney.status} />
              <h1 id="active-journey-heading" style={{ marginTop: "0.5rem", marginBottom: "0.25rem" }}>
                Active Journey: {activeJourney.destination_label}
              </h1>
              <p className="ns-muted" style={{ margin: 0, fontSize: "0.9rem" }}>
                Expected arrival: {activeJourney.expected_arrival_at}
              </p>
              <CheckInCountdown
                dueAtIso={activeJourney.next_checkin_due_at}
                status={activeJourney.status}
                currentCheckIn={activeJourney.current_checkin}
              />
            </div>
            <div style={{ display: "flex", gap: "0.6rem", flexWrap: "wrap" }}>
              <button
                type="button"
                className="ns-button ns-button-primary"
                disabled={actionMutation.isPending}
                onClick={() =>
                  actionMutation.mutate({
                    action: "checkin",
                    journeyId: activeJourney.journey_id,
                    checkinId: activeJourney.current_checkin?.checkin_id,
                  })
                }
              >
                Confirm Check-In
              </button>
              <button
                type="button"
                className="ns-button"
                disabled={actionMutation.isPending}
                onClick={() =>
                  actionMutation.mutate({ action: "safe", journeyId: activeJourney.journey_id })
                }
              >
                Mark Safe Arrival
              </button>
              <button
                type="button"
                className="ns-button"
                disabled={actionMutation.isPending}
                onClick={() =>
                  actionMutation.mutate({
                    action: activeJourney.status === "ESCALATING" ? "false-alarm" : "cancel",
                    journeyId: activeJourney.journey_id,
                  })
                }
              >
                {activeJourney.status === "ESCALATING" ? "Cancel False Alarm" : "Cancel Journey"}
              </button>
              {(activeJourney.status === "ACTIVE" || activeJourney.status === "OVERDUE") && (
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
              {authMode === "mock" && activeJourney.status === "ACTIVE" && (
                <button
                  type="button"
                  className="ns-button"
                  disabled={actionMutation.isPending}
                  onClick={() =>
                    actionMutation.mutate({
                      action: "simulate-deadline",
                      journeyId: activeJourney.journey_id,
                    })
                  }
                >
                  Simulate Missed Deadline
                </button>
              )}
              {authMode === "mock" &&
                (activeJourney.status === "OVERDUE" || activeJourney.status === "ESCALATING") && (
                  <button
                    type="button"
                    className="ns-button"
                    disabled={actionMutation.isPending}
                    onClick={() =>
                      actionMutation.mutate({
                        action: "simulate-escalation",
                        journeyId: activeJourney.journey_id,
                      })
                    }
                  >
                    Simulate Escalation Step
                  </button>
                )}
              <Link to={`/journeys/${activeJourney.journey_id}`} className="ns-button">
                View Timeline
              </Link>
            </div>
          </div>
          {actionMutation.isError && (
            <p className="ns-error-text" role="alert" style={{ marginTop: "0.75rem" }}>
              {actionMutation.error instanceof ApiError
                ? actionMutation.error.message
                : "Journey action failed."}
            </p>
          )}
        </section>
      )}

      {activeJourney && <RiskIndicatorCard journey={activeJourney} />}

      {activeJourney && (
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
          destinationLabel={activeJourney.destination_label}
          contactCount={activeJourney.contact_ids.length}
          onConfirm={(note) =>
            sosMutation.mutate({ journeyId: activeJourney.journey_id, note })
          }
          onClose={() => setSosDialogOpen(false)}
        />
      )}

      <section className="ns-card" aria-labelledby="create-journey-heading">
        <h2 id="create-journey-heading" style={{ marginTop: 0, fontSize: "1.125rem" }}>
          Create Journey
        </h2>
        {verifiedContacts.length === 0 && !contactsQuery.isLoading ? (
          <p className="ns-muted">
            You need at least one <strong>VERIFIED</strong> trusted contact before starting a
            journey. <Link to="/contacts">Add and verify a contact</Link>.
          </p>
        ) : (
          <form className="ns-form" onSubmit={handleSubmit}>
            <div className="ns-grid ns-grid-2">
              <label className="ns-field">
                <span className="ns-label">Origin (optional)</span>
                <input
                  className="ns-input"
                  type="text"
                  maxLength={160}
                  value={originLabel}
                  onChange={(e) => {
                    setOriginLabel(e.target.value);
                    setSubmitIdemKey(generateIdempotencyKey());
                  }}
                  placeholder="Office - MG Road"
                />
              </label>

              <label className="ns-field">
                <span className="ns-label">Destination</span>
                <input
                  className="ns-input"
                  type="text"
                  required
                  maxLength={160}
                  value={destinationLabel}
                  onChange={(e) => {
                    setDestinationLabel(e.target.value);
                    setSubmitIdemKey(generateIdempotencyKey());
                  }}
                  placeholder="Home - Indiranagar"
                />
              </label>
            </div>

            <div className="ns-grid ns-grid-2">
              <label className="ns-field">
                <span className="ns-label">Expected Arrival</span>
                <input
                  className="ns-input"
                  type="datetime-local"
                  required
                  value={arrivalLocal}
                  onChange={(e) => {
                    setArrivalLocal(e.target.value);
                    setSubmitIdemKey(generateIdempotencyKey());
                  }}
                />
              </label>

              <div className="ns-grid ns-grid-2">
                <label className="ns-field">
                  <span className="ns-label">Check-in Interval (min)</span>
                  <input
                    className="ns-input"
                    type="number"
                    min={1}
                    max={120}
                    required
                    value={intervalMinutes}
                    onChange={(e) => {
                      setIntervalMinutes(Number(e.target.value));
                      setSubmitIdemKey(generateIdempotencyKey());
                    }}
                  />
                </label>

                <label className="ns-field">
                  <span className="ns-label">Grace Period (min)</span>
                  <input
                    className="ns-input"
                    type="number"
                    min={1}
                    max={30}
                    required
                    value={graceMinutes}
                    onChange={(e) => {
                      setGraceMinutes(Number(e.target.value));
                      setSubmitIdemKey(generateIdempotencyKey());
                    }}
                  />
                </label>
              </div>
            </div>

            <fieldset
              style={{
                border: "1px solid var(--ns-border)",
                borderRadius: "var(--ns-radius-sm)",
                padding: "0.75rem 1rem",
              }}
            >
              <legend style={{ padding: "0 0.4rem", fontSize: "0.9rem", fontWeight: 600 }}>
                Verified Trusted Contacts
              </legend>
              <div style={{ display: "flex", gap: "1rem", flexWrap: "wrap" }}>
                {verifiedContacts.map((contact) => (
                  <label
                    key={contact.contact_id}
                    style={{ display: "inline-flex", gap: "0.4rem", alignItems: "center" }}
                  >
                    <input
                      type="checkbox"
                      checked={selectedContactIds.includes(contact.contact_id)}
                      onChange={() => toggleContact(contact.contact_id)}
                    />
                    <span>{contact.name}</span>
                  </label>
                ))}
              </div>
            </fieldset>

            <label style={{ display: "inline-flex", gap: "0.45rem", alignItems: "center" }}>
              <input
                type="checkbox"
                checked={startImmediately}
                onChange={(e) => {
                  setStartImmediately(e.target.checked);
                  setSubmitIdemKey(generateIdempotencyKey());
                }}
              />
              <span>Start journey immediately</span>
            </label>

            <div
              style={{
                padding: "0.75rem",
                borderRadius: "var(--ns-radius-sm)",
                border: "1px solid var(--ns-border)",
                backgroundColor: "var(--ns-bg-primary)",
              }}
            >
              <label style={{ display: "inline-flex", gap: "0.45rem", alignItems: "center" }}>
                <input
                  type="checkbox"
                  checked={locationSharingEnabled}
                  onChange={(e) => {
                    setLocationSharingEnabled(e.target.checked);
                    setSubmitIdemKey(generateIdempotencyKey());
                  }}
                />
                <span>Allow optional live location sharing for temporary tracking links</span>
              </label>
              <p className="ns-muted" style={{ margin: "0.4rem 0 0", fontSize: "0.85rem" }}>
                Coordinates are opt-in, retained up to 24 hours, requested only when you share
                while this tab is open (mobile browsers may pause GPS when locked), and can be
                revoked anytime.
              </p>
            </div>

            {formError && (
              <p className="ns-error-text" role="alert">
                {formError}
              </p>
            )}

            <div>
              <button
                type="submit"
                className="ns-button ns-button-primary"
                disabled={createMutation.isPending || (Boolean(activeJourney) && startImmediately)}
              >
                {createMutation.isPending ? "Creating..." : "Create Journey"}
              </button>
              {activeJourney && startImmediately && (
                <p className="ns-muted" style={{ marginBottom: 0, fontSize: "0.85rem" }}>
                  Complete or cancel your active journey before starting another (or uncheck
                  &ldquo;Start journey immediately&rdquo; to save as a draft).
                </p>
              )}
            </div>
          </form>
        )}
      </section>

      <section className="ns-card" aria-labelledby="journey-history-heading">
        <h2 id="journey-history-heading" style={{ marginTop: 0, fontSize: "1.125rem" }}>
          Journey History ({journeys.length})
        </h2>

        {journeysQuery.isLoading && (
          <p className="ns-muted" role="status">
            Loading journeys...
          </p>
        )}

        {journeysQuery.isError && (
          <p className="ns-error-text" role="alert">
            {journeysQuery.error instanceof ApiError
              ? journeysQuery.error.message
              : "Failed to load journeys."}
          </p>
        )}

        {!journeysQuery.isLoading && !journeysQuery.isError && journeys.length === 0 && (
          <p className="ns-muted">No journeys created yet.</p>
        )}

        <div className="ns-grid" style={{ gap: "0.85rem" }}>
          {journeys.map((journey) => (
            <article
              key={journey.journey_id}
              style={{
                padding: "1rem",
                borderRadius: "var(--ns-radius-sm)",
                border: "1px solid var(--ns-border)",
                backgroundColor: "var(--ns-bg-primary)",
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                gap: "1rem",
                flexWrap: "wrap",
              }}
            >
              <div>
                <strong>
                  {journey.origin_label ? `${journey.origin_label} -> ` : ""}
                  {journey.destination_label}
                </strong>
                <div className="ns-muted" style={{ fontSize: "0.88rem" }}>
                  Created {journey.created_at} &middot; Interval{" "}
                  {Math.round(journey.checkin_interval_seconds / 60)}m
                </div>
              </div>

              <div style={{ display: "flex", gap: "0.5rem", alignItems: "center", flexWrap: "wrap" }}>
                <JourneyStatusBadge status={journey.status} />
                {journey.status === "DRAFT" && (
                  <button
                    type="button"
                    className="ns-button ns-button-primary"
                    disabled={actionMutation.isPending || Boolean(activeJourney)}
                    onClick={() =>
                      actionMutation.mutate({ action: "start", journeyId: journey.journey_id })
                    }
                  >
                    Start
                  </button>
                )}
                <Link to={`/journeys/${journey.journey_id}`} className="ns-button">
                  Timeline
                </Link>
              </div>
            </article>
          ))}
        </div>
      </section>
    </div>
  );
}
