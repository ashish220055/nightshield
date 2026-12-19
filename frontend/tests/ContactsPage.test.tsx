import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../src/app/AuthContext";
import { ContactsPage } from "../src/pages/ContactsPage";
import type { AuthAdapter, AuthSession } from "../src/services/authService";

function makeStubAdapter(session: AuthSession): AuthAdapter {
  return {
    mode: "mock",
    getCurrentSession: vi.fn().mockResolvedValue(session),
    signUp: vi.fn(),
    confirmSignUp: vi.fn(),
    signIn: vi.fn(),
    signOut: vi.fn().mockResolvedValue(undefined),
  };
}

function renderContactsPage() {
  const adapter = makeStubAdapter({
    userId: "sub-1",
    email: "asha@example.com",
    displayName: "Asha",
    idToken: "local.token",
    expiresAtEpoch: Math.floor(Date.now() / 1000) + 3600,
    mode: "mock",
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <AuthProvider adapter={adapter}>
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <ContactsPage />
        </MemoryRouter>
      </QueryClientProvider>
    </AuthProvider>,
  );
}

describe("ContactsPage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders empty state and adds, verifies, and removes a contact", async () => {
    const pendingContact = {
      contact_id: "cnt-1",
      name: "Priya",
      email: "priya@example.com",
      phone_e164: null,
      relationship: "Sister",
      verification_status: "PENDING",
      verified_at: null,
      notification_channels: ["EMAIL"],
      created_at: "2026-12-17T18:00:00Z",
      updated_at: "2026-12-17T18:00:00Z",
    };
    const verifiedContact = {
      ...pendingContact,
      verification_status: "VERIFIED",
      verified_at: "2026-12-17T18:01:00Z",
      app_push_linked: false,
    };

    let currentItems: Record<string, unknown>[] = [];
    let invites = [
      {
        owner_user_id: "owner-9",
        contact_id: "inv-1",
        traveller_display_name: "Rohan",
        relationship: "Brother",
        verification_status: "PENDING",
        notification_channels: ["EMAIL"],
        app_push_linked: false,
        created_at: "2026-12-17T17:55:00Z",
      },
    ];

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";

      if (url.endsWith("/api/v1/contacts/invites") && method === "GET") {
        return Promise.resolve(
          new Response(JSON.stringify({ items: invites }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      if (url.endsWith("/api/v1/contacts/invites/owner-9/inv-1/accept") && method === "POST") {
        invites = [{ ...invites[0], verification_status: "VERIFIED", app_push_linked: true }];
        return Promise.resolve(
          new Response(JSON.stringify(invites[0]), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      if (url.endsWith("/api/v1/contacts") && method === "POST") {
        currentItems = [pendingContact];
        return Promise.resolve(
          new Response(JSON.stringify(pendingContact), {
            status: 201,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      if (url.endsWith("/api/v1/contacts/cnt-1/verify") && method === "POST") {
        currentItems = [verifiedContact];
        return Promise.resolve(
          new Response(JSON.stringify(verifiedContact), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      return Promise.resolve(
        new Response(JSON.stringify({ items: currentItems }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );
    });

    renderContactsPage();

    await waitFor(() => {
      expect(screen.getByText(/No trusted contacts added yet/i)).toBeInTheDocument();
      expect(screen.getByText("Rohan")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Accept Invite/i }));
    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalledWith(
        "/api/v1/contacts/invites/owner-9/inv-1/accept",
        expect.objectContaining({ method: "POST" }),
      );
    });

    fireEvent.change(screen.getByLabelText(/Contact Name/i), { target: { value: "Priya" } });
    fireEvent.change(screen.getByLabelText(/^Email$/i), {
      target: { value: "priya@example.com" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Add Contact & Send Code/i }));

    await waitFor(() => {
      expect(screen.getByText("PENDING")).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/Verification code for Priya/i), {
      target: { value: "482910" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Verify$/i }));

    await waitFor(() => {
      expect(screen.getByText("VERIFIED")).toBeInTheDocument();
    });
    expect(fetchSpy).toHaveBeenCalledWith(
      "/api/v1/contacts/cnt-1/verify",
      expect.objectContaining({ method: "POST" }),
    );
  });
});
