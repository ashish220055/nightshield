import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../src/app/AuthContext";
import { evaluateJourneyRisk } from "../src/domain/riskIndicators";
import { JourneyDetailPage } from "../src/pages/JourneyDetailPage";
import type { AuthAdapter, AuthSession } from "../src/services/authService";
import type { Journey, JourneyStatus } from "../src/types/api";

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

function makeJourney(status: JourneyStatus, overrides: Partial<Journey> = {}): Journey {
  return {
    journey_id: "jrn-sos-1",
    user_id: "sub-1",
    status,
    origin_label: "Office",
    destination_label: "Indiranagar",
    started_at: "2026-12-17T20:00:00Z",
    expected_arrival_at: "2026-12-17T21:30:00Z",
    checkin_interval_seconds: 900,
    grace_period_seconds: 180,
    next_checkin_due_at: "2026-12-17T20:15:00Z",
    current_checkin_id: "chk-1",
    escalation_level: status === "ESCALATING" ? 1 : 0,
    contact_ids: ["cnt-1"],
    location_sharing_enabled: false,
    share_expires_at: null,
    version: 1,
    created_at: "2026-12-17T20:00:00Z",
    updated_at: "2026-12-17T20:00:00Z",
    completed_at: null,
    cancelled_at: null,
    ...overrides,
  };
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("evaluateJourneyRisk", () => {
  it("evaluates transparent LOW, ELEVATED, and HIGH states cleanly", () => {
    const baseMs = Date.parse("2026-12-17T20:05:00Z");

    const onTime = evaluateJourneyRisk(makeJourney("ACTIVE"), { nowMs: baseMs });
    expect(onTime.level).toBe("LOW");
    expect(onTime.headline).toBe("On Schedule");

    const staleLoc = evaluateJourneyRisk(
      makeJourney("ACTIVE", { location_sharing_enabled: true }),
      { isLocationStale: true, nowMs: baseMs },
    );
    expect(staleLoc.level).toBe("ELEVATED");

    const overdue = evaluateJourneyRisk(makeJourney("OVERDUE"), { nowMs: baseMs });
    expect(overdue.level).toBe("ELEVATED");

    const escalating = evaluateJourneyRisk(makeJourney("ESCALATING"), { nowMs: baseMs });
    expect(escalating.level).toBe("HIGH");
  });
});

describe("SOS confirmation guard and false-alarm resolution", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("requires explicit confirmation before sending SOS and allows false-alarm cancellation", async () => {
    let journeyState = makeJourney("ACTIVE");

    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";

      if (url.endsWith("/sos") && method === "POST") {
        journeyState = makeJourney("ESCALATING", {
          version: 2,
          next_checkin_due_at: null,
        });
        return Promise.resolve(jsonResponse(journeyState));
      }
      if (url.endsWith("/cancel") && method === "POST") {
        journeyState = makeJourney("CANCELLED", {
          version: 3,
          next_checkin_due_at: null,
          cancelled_at: "2026-12-17T20:03:00Z",
        });
        return Promise.resolve(jsonResponse(journeyState));
      }
      if (url.endsWith("/events")) return Promise.resolve(jsonResponse({ items: [] }));
      if (url.endsWith("/notifications")) return Promise.resolve(jsonResponse({ items: [] }));
      if (url.endsWith("/dev/mock-notifications")) return Promise.resolve(jsonResponse({ items: [] }));
      if (url.endsWith("/shares")) return Promise.resolve(jsonResponse({ items: [] }));
      return Promise.resolve(jsonResponse(journeyState));
    });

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
          <MemoryRouter initialEntries={["/journeys/jrn-sos-1"]}>
            <Routes>
              <Route path="/journeys/:id" element={<JourneyDetailPage />} />
            </Routes>
          </MemoryRouter>
        </QueryClientProvider>
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Trigger SOS" })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Trigger SOS" }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByText(/112/i)).toBeInTheDocument();

    const confirmBtn = screen.getByRole("button", { name: "Send SOS Alert Now" });
    expect(confirmBtn).toBeDisabled();

    fireEvent.change(screen.getByPlaceholderText(/Stopped near main gate/i), {
      target: { value: "Need quick callback" },
    });
    fireEvent.click(screen.getByRole("checkbox", { name: /I confirm this is intentional/i }));
    expect(confirmBtn).not.toBeDisabled();
    fireEvent.click(confirmBtn);

    await waitFor(() => {
      expect(screen.getByText("HIGH")).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: "Cancel False Alarm" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Cancel False Alarm" }));
    await waitFor(() => {
      expect(screen.getByText("CANCELLED")).toBeInTheDocument();
    });

    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/v1/journeys/jrn-sos-1/sos"),
      expect.objectContaining({ method: "POST" }),
    );
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/v1/journeys/jrn-sos-1/cancel"),
      expect.objectContaining({ method: "POST" }),
    );
  });
});
