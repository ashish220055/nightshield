import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../src/app/AuthContext";
import { JourneyDetailPage } from "../src/pages/JourneyDetailPage";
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

describe("JourneyDetailPage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders journey details and audit event timeline", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            journey_id: "jrn-42",
            user_id: "sub-1",
            status: "SAFE",
            origin_label: "Office",
            destination_label: "Home",
            started_at: "2026-12-17T18:00:00Z",
            expected_arrival_at: "2026-12-17T19:00:00Z",
            checkin_interval_seconds: 900,
            grace_period_seconds: 180,
            next_checkin_due_at: null,
            current_checkin_id: null,
            escalation_level: 0,
            contact_ids: ["cnt-1"],
            location_sharing_enabled: false,
            share_expires_at: null,
            version: 2,
            created_at: "2026-12-17T18:00:00Z",
            updated_at: "2026-12-17T18:10:00Z",
            completed_at: "2026-12-17T18:10:00Z",
            cancelled_at: null,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            items: [
              {
                event_id: "evt-1",
                event_type: "JOURNEY_STARTED",
                actor_type: "TRAVELLER",
                summary: "Journey created and started.",
                metadata: {},
                occurred_at: "2026-12-17T18:00:00Z",
              },
              {
                event_id: "evt-2",
                event_type: "SAFE_ARRIVAL",
                actor_type: "TRAVELLER",
                summary: "Traveller marked safe arrival.",
                metadata: {},
                occurred_at: "2026-12-17T18:10:00Z",
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            items: [
              {
                notification_id: "notif-1",
                journey_id: "jrn-42",
                event_id: "evt-esc-1",
                recipient_contact_id: "cnt-1",
                channel: "EMAIL",
                template_key: "ESCALATION_MISSED_CHECKIN",
                status: "SENT",
                attempt_count: 1,
                provider_message_id: "mock-msg-1",
                last_error_code: null,
                created_at: "2026-12-17T18:05:00Z",
                updated_at: "2026-12-17T18:05:01Z",
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            items: [
              {
                notification_id: "notif-1",
                journey_id: "jrn-42",
                channel: "EMAIL",
                template_key: "ESCALATION_MISSED_CHECKIN",
                message_text:
                  "NightShield notice (stage 1): Asha missed a scheduled check-in.",
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ items: [] }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );

    const adapter = makeStubAdapter({
      userId: "sub-1",
      email: "asha@example.com",
      displayName: "Asha",
      idToken: "local.token",
      expiresAtEpoch: Math.floor(Date.now() / 1000) + 3600,
      mode: "mock",
    });

    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <AuthProvider adapter={adapter}>
        <QueryClientProvider client={client}>
          <MemoryRouter initialEntries={["/journeys/jrn-42"]}>
            <Routes>
              <Route path="/journeys/:id" element={<JourneyDetailPage />} />
            </Routes>
          </MemoryRouter>
        </QueryClientProvider>
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("Home")).toBeInTheDocument();
    });
    expect(screen.getByText("JOURNEY_STARTED")).toBeInTheDocument();
    expect(screen.getByText("SAFE_ARRIVAL")).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText("ESCALATION_MISSED_CHECKIN")).toBeInTheDocument();
    });
    expect(screen.getByText("SENT")).toBeInTheDocument();
    expect(screen.getByText(/missed a scheduled check-in/i)).toBeInTheDocument();
  });
});
