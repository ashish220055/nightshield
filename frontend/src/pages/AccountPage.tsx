import { useEffect, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "../app/authContextDef";
import { ApiError } from "../services/apiClient";
import { fetchMe, updateMe } from "../services/userService";

const COMMON_TIMEZONES = [
  "Asia/Kolkata",
  "UTC",
  "Europe/London",
  "America/New_York",
  "America/Los_Angeles",
  "Asia/Singapore",
];

export function AccountPage() {
  const { session, signOut } = useAuth();
  const queryClient = useQueryClient();
  const token = session?.idToken ?? "";

  const { data, isLoading, isError, error } = useQuery({
    queryKey: ["me", session?.userId],
    queryFn: () => fetchMe(token),
    enabled: Boolean(token),
    retry: false,
  });

  const [displayName, setDisplayName] = useState("");
  const [phoneE164, setPhoneE164] = useState("");
  const [timezone, setTimezone] = useState("Asia/Kolkata");
  const [leadSeconds, setLeadSeconds] = useState(120);
  const [preferredChannel, setPreferredChannel] = useState<"EMAIL" | "SMS">("EMAIL");
  const [saveMessage, setSaveMessage] = useState<string | null>(null);

  useEffect(() => {
    if (data) {
      setDisplayName(data.display_name);
      setPhoneE164(data.phone_e164 ?? "");
      setTimezone(data.timezone);
      setLeadSeconds(data.preferences.reminder_lead_seconds);
      setPreferredChannel(data.preferences.preferred_channel);
    }
  }, [data]);

  useEffect(() => {
    if (error instanceof ApiError && error.status === 401) {
      void signOut();
    }
  }, [error, signOut]);

  const mutation = useMutation({
    mutationFn: () =>
      updateMe(token, {
        display_name: displayName.trim(),
        phone_e164: phoneE164.trim() ? phoneE164.trim() : null,
        timezone: timezone.trim(),
        preferences: {
          reminder_lead_seconds: Number(leadSeconds),
          preferred_channel: preferredChannel,
        },
      }),
    onSuccess: (updated) => {
      queryClient.setQueryData(["me", session?.userId], updated);
      setSaveMessage("Profile preferences saved.");
    },
    onError: () => {
      setSaveMessage(null);
    },
  });

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaveMessage(null);
    mutation.mutate();
  }

  return (
    <div className="ns-grid" style={{ gap: "1.25rem" }}>
      <section className="ns-card" aria-labelledby="account-heading">
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            gap: "1rem",
          }}
        >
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
            {error instanceof ApiError
              ? `${error.message} (${error.code})`
              : "Failed to load profile."}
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

      {data && (
        <section className="ns-card" aria-labelledby="edit-profile-heading">
          <h2 id="edit-profile-heading" style={{ marginTop: 0, fontSize: "1.125rem" }}>
            Profile &amp; Reminder Preferences
          </h2>
          <form className="ns-form" onSubmit={handleSubmit}>
            <div className="ns-grid ns-grid-2">
              <label className="ns-field">
                <span className="ns-label">Display Name</span>
                <input
                  className="ns-input"
                  type="text"
                  required
                  maxLength={100}
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                />
              </label>

              <label className="ns-field">
                <span className="ns-label">Phone (E.164 optional)</span>
                <input
                  className="ns-input"
                  type="tel"
                  value={phoneE164}
                  onChange={(e) => setPhoneE164(e.target.value)}
                  placeholder="+919876543210"
                />
              </label>
            </div>

            <div className="ns-grid ns-grid-2">
              <label className="ns-field">
                <span className="ns-label">IANA Timezone</span>
                <input
                  className="ns-input"
                  list="ns-timezones"
                  required
                  value={timezone}
                  onChange={(e) => setTimezone(e.target.value)}
                />
                <datalist id="ns-timezones">
                  {COMMON_TIMEZONES.map((tz) => (
                    <option key={tz} value={tz} />
                  ))}
                </datalist>
              </label>

              <label className="ns-field">
                <span className="ns-label">Reminder Lead Time (seconds)</span>
                <input
                  className="ns-input"
                  type="number"
                  min={30}
                  max={900}
                  required
                  value={leadSeconds}
                  onChange={(e) => setLeadSeconds(Number(e.target.value))}
                />
              </label>
            </div>

            <label className="ns-field" style={{ maxWidth: "240px" }}>
              <span className="ns-label">Preferred Reminder Channel</span>
              <select
                className="ns-input"
                value={preferredChannel}
                onChange={(e) => setPreferredChannel(e.target.value as "EMAIL" | "SMS")}
              >
                <option value="EMAIL">EMAIL</option>
                <option value="SMS">SMS</option>
              </select>
            </label>

            {mutation.isError && (
              <p className="ns-error-text" role="alert">
                {mutation.error instanceof ApiError
                  ? mutation.error.message
                  : "Failed to save profile."}
              </p>
            )}

            {saveMessage && (
              <p role="status" style={{ color: "var(--ns-safe)", margin: 0 }}>
                {saveMessage}
              </p>
            )}

            <div>
              <button
                type="submit"
                className="ns-button ns-button-primary"
                disabled={mutation.isPending}
              >
                {mutation.isPending ? "Saving..." : "Save Profile"}
              </button>
            </div>
          </form>
        </section>
      )}
    </div>
  );
}
