import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../src/app/AuthContext";
import { JourneysPage } from "../src/pages/JourneysPage";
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

function renderJourneysPage() {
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
          <JourneysPage />
        </MemoryRouter>
      </QueryClientProvider>
    </AuthProvider>,
  );
}

describe("JourneysPage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("creates an active journey with Idempotency-Key and marks safe arrival", async () => {
    const activeJourney = {
      journey_id: "jrn-1",
      user_id: "sub-1",
      status: "ACTIVE",
      origin_label: "Office",
      destination_label: "Home - Indiranagar",
      started_at: "2026-12-17T18:00:00Z",
      expected_arrival_at: "2026-12-17T19:00:00Z",
      checkin_interval_seconds: 900,
      grace_period_seconds: 180,
      next_checkin_due_at: "2026-12-17T18:15:00Z",
      current_checkin_id: "chk-1",
      current_checkin: {
        checkin_id: "chk-1",
        sequence: 1,
        status: "PENDING",
        due_at: "2026-12-17T18:15:00Z",
        reminder_at: "2026-12-17T18:13:00Z",
        confirmed_at: null,
      },
      escalation_level: 0,
      contact_ids: ["cnt-1"],
      location_sharing_enabled: false,
      share_expires_at: null,
      version: 1,
      created_at: "2026-12-17T18:00:00Z",
      updated_at: "2026-12-17T18:00:00Z",
      completed_at: null,
      cancelled_at: null,
    };
    const confirmedJourney = {
      ...activeJourney,
      version: 2,
      next_checkin_due_at: "2026-12-17T18:20:00Z",
      current_checkin_id: "chk-2",
      current_checkin: {
        checkin_id: "chk-2",
        sequence: 2,
        status: "PENDING",
        due_at: "2026-12-17T18:20:00Z",
        reminder_at: "2026-12-17T18:18:00Z",
        confirmed_at: null,
      },
    };
    const safeJourney = {
      ...confirmedJourney,
      status: "SAFE",
      version: 3,
      completed_at: "2026-12-17T18:10:00Z",
    };

    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ items: [], next_token: null }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            items: [
              {
                contact_id: "cnt-1",
                name: "Priya",
                email: "priya@example.com",
                phone_e164: null,
                relationship: "Sister",
                verification_status: "VERIFIED",
                verified_at: "2026-12-17T17:00:00Z",
                notification_channels: ["EMAIL"],
                created_at: "2026-12-17T17:00:00Z",
                updated_at: "2026-12-17T17:00:00Z",
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(activeJourney), {
          status: 201,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ items: [activeJourney], next_token: null }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(confirmedJourney), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ items: [confirmedJourney], next_token: null }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(safeJourney), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ items: [safeJourney], next_token: null }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );

    renderJourneysPage();

    await waitFor(() => {
      expect(screen.getByText("Priya")).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/Destination/i), {
      target: { value: "Home - Indiranagar" },
    });
    fireEvent.click(screen.getByLabelText("Priya"));
    fireEvent.click(screen.getByRole("button", { name: /Create Journey/i }));

    await waitFor(() => {
      expect(screen.getByText(/Active Journey: Home - Indiranagar/i)).toBeInTheDocument();
    });
    expect(fetchSpy).toHaveBeenCalledWith(
      "/api/v1/journeys",
      expect.objectContaining({
        method: "POST",
        headers: expect.objectContaining({
          "Idempotency-Key": expect.any(String),
        }),
      }),
    );

    fireEvent.click(screen.getByRole("button", { name: /Confirm Check-In/i }));
    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalledWith(
        "/api/v1/journeys/jrn-1/check-ins",
        expect.objectContaining({ method: "POST" }),
      );
    });

    fireEvent.click(screen.getByRole("button", { name: /Mark Safe Arrival/i }));

    await waitFor(() => {
      expect(screen.getByText("SAFE")).toBeInTheDocument();
    });
  });
});
