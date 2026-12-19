import type {
  ContactListResponse,
  CreateContactRequest,
  IncomingContactInvite,
  IncomingContactInviteListResponse,
  MockVerificationChallenge,
  TrustedContact,
} from "../types/api";
import { apiFetch } from "./apiClient";

export function listContacts(token: string): Promise<ContactListResponse> {
  return apiFetch<ContactListResponse>("/api/v1/contacts", { token });
}

export function createContact(
  token: string,
  payload: CreateContactRequest,
): Promise<TrustedContact> {
  return apiFetch<TrustedContact>("/api/v1/contacts", {
    method: "POST",
    token,
    body: JSON.stringify(payload),
  });
}

export function verifyContact(
  token: string,
  contactId: string,
  code: string,
): Promise<TrustedContact> {
  return apiFetch<TrustedContact>(`/api/v1/contacts/${encodeURIComponent(contactId)}/verify`, {
    method: "POST",
    token,
    body: JSON.stringify({ code }),
  });
}

export function deleteContact(
  token: string,
  contactId: string,
): Promise<{ deleted: boolean; contact_id: string }> {
  return apiFetch<{ deleted: boolean; contact_id: string }>(
    `/api/v1/contacts/${encodeURIComponent(contactId)}`,
    {
      method: "DELETE",
      token,
    },
  );
}

export function listIncomingInvites(token: string): Promise<IncomingContactInviteListResponse> {
  return apiFetch<IncomingContactInviteListResponse>("/api/v1/contacts/invites", { token });
}

export function acceptContactInvite(
  token: string,
  ownerUserId: string,
  contactId: string,
): Promise<IncomingContactInvite> {
  return apiFetch<IncomingContactInvite>(
    `/api/v1/contacts/invites/${encodeURIComponent(ownerUserId)}/${encodeURIComponent(contactId)}/accept`,
    { method: "POST", token },
  );
}

export function declineContactInvite(
  token: string,
  ownerUserId: string,
  contactId: string,
): Promise<IncomingContactInvite> {
  return apiFetch<IncomingContactInvite>(
    `/api/v1/contacts/invites/${encodeURIComponent(ownerUserId)}/${encodeURIComponent(contactId)}/decline`,
    { method: "POST", token },
  );
}

export function fetchMockVerifications(): Promise<{ items: MockVerificationChallenge[] }> {
  return apiFetch<{ items: MockVerificationChallenge[] }>("/api/v1/dev/mock-verifications");
}
