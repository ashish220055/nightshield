import { useEffect, useState, type FormEvent } from "react";

interface SosConfirmDialogProps {
  isOpen: boolean;
  isSubmitting: boolean;
  errorMessage?: string | null;
  destinationLabel: string;
  contactCount: number;
  onConfirm: (note: string) => void;
  onClose: () => void;
}

export function SosConfirmDialog({
  isOpen,
  isSubmitting,
  errorMessage,
  destinationLabel,
  contactCount,
  onConfirm,
  onClose,
}: SosConfirmDialogProps) {
  const [acknowledged, setAcknowledged] = useState(false);
  const [note, setNote] = useState("");

  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !isSubmitting) {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, isSubmitting, onClose]);

  if (!isOpen) {
    return null;
  }

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (!acknowledged || isSubmitting) return;
    onConfirm(note.trim());
  };

  return (
    <div className="ns-modal-backdrop" role="presentation">
      <div
        className="ns-card ns-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="sos-dialog-title"
      >
        <h2 id="sos-dialog-title" style={{ marginTop: 0, color: "var(--ns-danger)" }}>
          Confirm Urgent SOS Alert
        </h2>

        <p style={{ marginTop: 0 }}>
          Sending an SOS alert for <strong>{destinationLabel}</strong> will immediately move your
          journey to <strong>ESCALATING</strong> and notify{" "}
          <strong>{contactCount}</strong> verified contact{contactCount === 1 ? "" : "s"}.
        </p>

        <div className="ns-banner" role="note" style={{ marginBottom: "1rem" }}>
          <strong>Important safety limitation:</strong> NightShield notifies your designated trusted
          contacts only. It does <strong>not</strong> dispatch police, ambulance, or emergency
          services. If you are in immediate physical danger, dial local emergency services (e.g.{" "}
          <strong>112</strong> or <strong>911</strong>) directly.
        </div>

        <form onSubmit={handleSubmit} className="ns-form" style={{ marginTop: 0 }}>
          <label className="ns-field">
            <span className="ns-label">Optional context note (max 280 chars)</span>
            <input
              className="ns-input"
              maxLength={280}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Example: Stopped near main gate, please call me"
              disabled={isSubmitting}
            />
          </label>

          <label style={{ display: "flex", gap: "0.5rem", alignItems: "flex-start" }}>
            <input
              type="checkbox"
              checked={acknowledged}
              onChange={(e) => setAcknowledged(e.target.checked)}
              disabled={isSubmitting}
              style={{ marginTop: "0.25rem" }}
            />
            <span>
              I confirm this is intentional and want NightShield to immediately notify my trusted
              contacts.
            </span>
          </label>

          {errorMessage && (
            <p className="ns-error-text" role="alert">
              {errorMessage}
            </p>
          )}

          <div style={{ display: "flex", gap: "0.65rem", justifyContent: "flex-end", flexWrap: "wrap" }}>
            <button
              type="button"
              className="ns-button"
              onClick={onClose}
              disabled={isSubmitting}
            >
              Cancel
            </button>
            <button
              type="submit"
              className="ns-button ns-button-danger"
              disabled={!acknowledged || isSubmitting}
            >
              {isSubmitting ? "Sending SOS..." : "Send SOS Alert Now"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
