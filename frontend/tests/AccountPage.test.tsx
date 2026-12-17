import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../src/app/AuthContext";
import { AccountPage } from "../src/pages/AccountPage";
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

describe("AccountPage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("loads authenticated profile with Bearer token", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          user_id: "sub-99",
          display_name: "Meera",
          email: "meera@example.com",
          phone_e164: null,
          timezone: "Asia/Kolkata",
          preferences: { reminder_lead_seconds: 120, preferred_channel: "EMAIL" },
          active_journey_id: null,
          created_at: "2026-12-17T18:00:00Z",
          updated_at: "2026-12-17T18:00:00Z",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    const adapter = makeStubAdapter({
      userId: "sub-99",
      email: "meera@example.com",
      displayName: "Meera",
      idToken: "local.testtoken",
      expiresAtEpoch: Math.floor(Date.now() / 1000) + 3600,
      mode: "mock",
    });

    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <AuthProvider adapter={adapter}>
        <QueryClientProvider client={client}>
          <MemoryRouter>
            <AccountPage />
          </MemoryRouter>
        </QueryClientProvider>
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("Meera")).toBeInTheDocument();
    });
    expect(screen.getByText("Asia/Kolkata")).toBeInTheDocument();
    expect(fetchSpy).toHaveBeenCalledWith(
      "/api/v1/me",
      expect.objectContaining({
        headers: expect.objectContaining({
          Authorization: "Bearer local.testtoken",
        }),
      }),
    );
  });

  it("signs out automatically when /api/v1/me returns 401", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error: {
            code: "UNAUTHORIZED",
            message: "Authentication required.",
            request_id: "req-401",
          },
        }),
        { status: 401, headers: { "Content-Type": "application/json" } },
      ),
    );

    const adapter = makeStubAdapter({
      userId: "sub-99",
      email: "meera@example.com",
      displayName: "Meera",
      idToken: "local.expired",
      expiresAtEpoch: Math.floor(Date.now() / 1000) + 3600,
      mode: "mock",
    });

    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <AuthProvider adapter={adapter}>
        <QueryClientProvider client={client}>
          <MemoryRouter>
            <AccountPage />
          </MemoryRouter>
        </QueryClientProvider>
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(adapter.signOut).toHaveBeenCalledTimes(1);
    });
  });
});
