import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "../app/authContextDef";
import { ApiError } from "../services/apiClient";
import {
  acceptContactInvite,
  createContact,
  declineContactInvite,
  deleteContact,
  fetchMockVerifications,
  listContacts,
  listIncomingInvites,
  verifyContact,
} from "../services/contactService";
import type { NotificationChannel } from "../types/api";

export function ContactsPage() {
  const { session, authMode } = useAuth();
  const queryClient = useQueryClient();
  const token = session?.idToken ?? "";

  const [name, setName] = useState("");
  const [relationship, setRelationship] = useState("");
  const [email, setEmail] = useState("");
  const [phoneE164, setPhoneE164] = useState("");
  const [useEmail, setUseEmail] = useState(true);
  const [usePush, setUsePush] = useState(true);
  const [useSms, setUseSms] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const [otpInputs, setOtpInputs] = useState<Record<string, string>>({});
  const [verifyErrors, setVerifyErrors] = useState<Record<string, string>>({});
  const [showMockInbox, setShowMockInbox] = useState(false);

  const contactsQuery = useQuery({
    queryKey: ["contacts", session?.userId],
    queryFn: () => listContacts(token),
    enabled: Boolean(token),
  });

  const invitesQuery = useQuery({
    queryKey: ["contact-invites", session?.userId],
    queryFn: () => listIncomingInvites(token),
    enabled: Boolean(token),
  });

  const mockInboxQuery = useQuery({
    queryKey: ["mock-verifications"],
    queryFn: fetchMockVerifications,
    enabled: authMode === "mock" && showMockInbox,
  });

  const createMutation = useMutation({
    mutationFn: () => {
      const channels: NotificationChannel[] = [];
      if (useEmail) channels.push("EMAIL");
      if (usePush) channels.push("PUSH");
      if (useSms) channels.push("SMS");
      return createContact(token, {
        name: name.trim(),
        relationship: relationship.trim() || null,
        email: email.trim() || null,
        phone_e164: phoneE164.trim() || null,
        notification_channels: channels,
      });
    },
    onSuccess: () => {
      setName("");
      setRelationship("");
      setEmail("");
      setPhoneE164("");
      setFormError(null);
      void queryClient.invalidateQueries({ queryKey: ["contacts", session?.userId] });
      if (showMockInbox) {
        void queryClient.invalidateQueries({ queryKey: ["mock-verifications"] });
      }
    },
    onError: (err) => {
      setFormError(err instanceof Error ? err.message : "Failed to add contact.");
    },
  });

  const verifyMutation = useMutation({
    mutationFn: ({ contactId, code }: { contactId: string; code: string }) =>
      verifyContact(token, contactId, code),
    onSuccess: (_, variables) => {
      setVerifyErrors((prev) => {
        const next = { ...prev };
        delete next[variables.contactId];
        return next;
      });
      void queryClient.invalidateQueries({ queryKey: ["contacts", session?.userId] });
    },
    onError: (err, variables) => {
      setVerifyErrors((prev) => ({
        ...prev,
        [variables.contactId]:
          err instanceof Error ? err.message : "Verification code rejected.",
      }));
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (contactId: string) => deleteContact(token, contactId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["contacts", session?.userId] });
    },
  });

  const acceptInviteMutation = useMutation({
    mutationFn: ({ ownerUserId, contactId }: { ownerUserId: string; contactId: string }) =>
      acceptContactInvite(token, ownerUserId, contactId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["contact-invites", session?.userId] });
    },
  });

  const declineInviteMutation = useMutation({
    mutationFn: ({ ownerUserId, contactId }: { ownerUserId: string; contactId: string }) =>
      declineContactInvite(token, ownerUserId, contactId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["contact-invites", session?.userId] });
    },
  });

  function handleAddContact(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!useEmail && !usePush && !useSms) {
      setFormError("Select at least one notification channel (Email, App Push, or SMS).");
      return;
    }
    setFormError(null);
    createMutation.mutate();
  }

  const contacts = contactsQuery.data?.items ?? [];
  const invites = invitesQuery.data?.items ?? [];

  return (
    <div className="ns-grid" style={{ gap: "1.25rem" }}>
      <section className="ns-card" aria-labelledby="contacts-heading">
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
            <h1 id="contacts-heading" style={{ margin: 0 }}>
              Trusted Contacts
            </h1>
            <p className="ns-muted" style={{ marginBottom: 0 }}>
              Only <strong>VERIFIED</strong> contacts can receive missed check-in escalations or
              SOS alerts.
            </p>
          </div>

          {authMode === "mock" && (
            <button
              type="button"
              className="ns-button"
              onClick={() => setShowMockInbox((prev) => !prev)}
            >
              {showMockInbox ? "Hide Mock OTP Inbox" : "Show Mock OTP Inbox"}
            </button>
          )}
        </div>

        {authMode === "mock" && showMockInbox && (
          <div
            style={{
              marginTop: "1rem",
              padding: "0.9rem",
              borderRadius: "var(--ns-radius-sm)",
              border: "1px solid var(--ns-border)",
              backgroundColor: "var(--ns-bg-primary)",
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <strong>Local Mock Verification Inbox</strong>
              <button
                type="button"
                className="ns-button"
                onClick={() => void mockInboxQuery.refetch()}
              >
                Refresh
              </button>
            </div>
            {mockInboxQuery.data?.items.length ? (
              <ul className="ns-list">
                {mockInboxQuery.data.items.map((item) => (
                  <li key={item.challenge_id}>
                    <code>{item.code}</code> ({item.channel} &rarr; {item.destination_masked})
                  </li>
                ))}
              </ul>
            ) : (
              <p className="ns-muted" style={{ marginBottom: 0 }}>
                No mock challenges recorded yet.
              </p>
            )}
          </div>
        )}
      </section>

      <section className="ns-card" aria-labelledby="add-contact-heading">
        <h2 id="add-contact-heading" style={{ marginTop: 0, fontSize: "1.125rem" }}>
          Add Trusted Contact
        </h2>
        <form className="ns-form" onSubmit={handleAddContact}>
          <div className="ns-grid ns-grid-2">
            <label className="ns-field">
              <span className="ns-label">Contact Name</span>
              <input
                className="ns-input"
                type="text"
                required
                maxLength={100}
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Priya"
              />
            </label>

            <label className="ns-field">
              <span className="ns-label">Relationship (optional)</span>
              <input
                className="ns-input"
                type="text"
                maxLength={60}
                value={relationship}
                onChange={(e) => setRelationship(e.target.value)}
                placeholder="Sister / Roommate"
              />
            </label>
          </div>

          <div className="ns-grid ns-grid-2">
            <label className="ns-field">
              <span className="ns-label">Email</span>
              <input
                className="ns-input"
                type="email"
                required={useEmail || usePush}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="priya@example.com"
              />
            </label>

            <label className="ns-field">
              <span className="ns-label">Phone (E.164)</span>
              <input
                className="ns-input"
                type="tel"
                required={useSms}
                value={phoneE164}
                onChange={(e) => setPhoneE164(e.target.value)}
                placeholder="+919876543210"
              />
            </label>
          </div>

          <div style={{ display: "flex", gap: "1.25rem", alignItems: "center", flexWrap: "wrap" }}>
            <label style={{ display: "inline-flex", gap: "0.4rem", alignItems: "center" }}>
              <input
                type="checkbox"
                checked={useEmail}
                onChange={(e) => setUseEmail(e.target.checked)}
              />
              <span>Notify via Email</span>
            </label>
            <label style={{ display: "inline-flex", gap: "0.4rem", alignItems: "center" }}>
              <input
                type="checkbox"
                checked={usePush}
                onChange={(e) => setUsePush(e.target.checked)}
              />
              <span>Notify via App Push (FCM)</span>
            </label>
            <label style={{ display: "inline-flex", gap: "0.4rem", alignItems: "center" }}>
              <input
                type="checkbox"
                checked={useSms}
                onChange={(e) => setUseSms(e.target.checked)}
              />
              <span>Notify via SMS</span>
            </label>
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
              disabled={createMutation.isPending}
            >
              {createMutation.isPending ? "Adding..." : "Add Contact & Send Code"}
            </button>
          </div>
        </form>
      </section>

      <section className="ns-card" aria-labelledby="contacts-list-heading">
        <h2 id="contacts-list-heading" style={{ marginTop: 0, fontSize: "1.125rem" }}>
          Your Contacts ({contacts.length})
        </h2>

        {contactsQuery.isLoading && (
          <p className="ns-muted" role="status">
            Loading trusted contacts...
          </p>
        )}

        {contactsQuery.isError && (
          <p className="ns-error-text" role="alert">
            {contactsQuery.error instanceof ApiError
              ? contactsQuery.error.message
              : "Failed to load contacts."}
          </p>
        )}

        {!contactsQuery.isLoading && !contactsQuery.isError && contacts.length === 0 && (
          <p className="ns-muted">No trusted contacts added yet.</p>
        )}

        <div className="ns-grid" style={{ gap: "0.9rem" }}>
          {contacts.map((contact) => (
            <article
              key={contact.contact_id}
              style={{
                padding: "1rem",
                borderRadius: "var(--ns-radius-sm)",
                border: "1px solid var(--ns-border)",
                backgroundColor: "var(--ns-bg-primary)",
              }}
            >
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
                  <strong>{contact.name}</strong>
                  {contact.relationship && (
                    <span className="ns-muted"> &middot; {contact.relationship}</span>
                  )}
                  <div className="ns-muted" style={{ fontSize: "0.9rem" }}>
                    {[contact.email, contact.phone_e164].filter(Boolean).join(" • ")} (
                    {contact.notification_channels.join(", ")})
                  </div>
                </div>

                <div style={{ display: "flex", gap: "0.6rem", alignItems: "center", flexWrap: "wrap" }}>
                  {contact.app_push_linked && (
                    <span className="ns-badge ns-badge-ok">APP PUSH LINKED</span>
                  )}
                  <span
                    className={`ns-badge ${
                      contact.verification_status === "VERIFIED" ? "ns-badge-ok" : "ns-badge-warn"
                    }`}
                  >
                    {contact.verification_status}
                  </span>
                  <button
                    type="button"
                    className="ns-button"
                    onClick={() => deleteMutation.mutate(contact.contact_id)}
                    disabled={deleteMutation.isPending}
                  >
                    Remove
                  </button>
                </div>
              </div>

              {contact.verification_status === "PENDING" && (
                <div
                  style={{
                    marginTop: "0.75rem",
                    display: "flex",
                    gap: "0.6rem",
                    alignItems: "center",
                    flexWrap: "wrap",
                  }}
                >
                  <input
                    className="ns-input"
                    style={{ maxWidth: "180px" }}
                    type="text"
                    aria-label={`Verification code for ${contact.name}`}
                    placeholder="6-digit code"
                    value={otpInputs[contact.contact_id] ?? ""}
                    onChange={(e) =>
                      setOtpInputs((prev) => ({
                        ...prev,
                        [contact.contact_id]: e.target.value,
                      }))
                    }
                  />
                  <button
                    type="button"
                    className="ns-button ns-button-primary"
                    disabled={verifyMutation.isPending}
                    onClick={() =>
                      verifyMutation.mutate({
                        contactId: contact.contact_id,
                        code: otpInputs[contact.contact_id] ?? "",
                      })
                    }
                  >
                    Verify
                  </button>
                  {verifyErrors[contact.contact_id] && (
                    <span className="ns-error-text" role="alert">
                      {verifyErrors[contact.contact_id]}
                    </span>
                  )}
                </div>
              )}
            </article>
          ))}
        </div>
      </section>

      {invites.length > 0 && (
        <section className="ns-card" aria-labelledby="contact-invites-heading">
          <h2 id="contact-invites-heading" style={{ marginTop: 0, fontSize: "1.125rem" }}>
            Incoming Trusted Contact Invites ({invites.length})
          </h2>
          <p className="ns-muted">
            Travellers listed your email as a trusted contact. Accept to receive instant app push
            and email safety alerts.
          </p>
          <div className="ns-grid" style={{ gap: "0.9rem" }}>
            {invites.map((invite) => (
              <article
                key={`${invite.owner_user_id}:${invite.contact_id}`}
                style={{
                  padding: "1rem",
                  borderRadius: "var(--ns-radius-sm)",
                  border: "1px solid var(--ns-border)",
                  backgroundColor: "var(--ns-bg-primary)",
                }}
              >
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
                    <strong>{invite.traveller_display_name}</strong>
                    {invite.relationship && (
                      <span className="ns-muted"> &middot; {invite.relationship}</span>
                    )}
                    <div className="ns-muted" style={{ fontSize: "0.9rem" }}>
                      Status: {invite.verification_status} (
                      {invite.notification_channels.join(", ")})
                    </div>
                  </div>
                  <div style={{ display: "flex", gap: "0.6rem", alignItems: "center" }}>
                    {invite.verification_status === "PENDING" && (
                      <button
                        type="button"
                        className="ns-button ns-button-primary"
                        disabled={acceptInviteMutation.isPending}
                        onClick={() =>
                          acceptInviteMutation.mutate({
                            ownerUserId: invite.owner_user_id,
                            contactId: invite.contact_id,
                          })
                        }
                      >
                        Accept Invite
                      </button>
                    )}
                    <button
                      type="button"
                      className="ns-button"
                      disabled={declineInviteMutation.isPending}
                      onClick={() =>
                        declineInviteMutation.mutate({
                          ownerUserId: invite.owner_user_id,
                          contactId: invite.contact_id,
                        })
                      }
                    >
                      Decline
                    </button>
                  </div>
                </div>
              </article>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
