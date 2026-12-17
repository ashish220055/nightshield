import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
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

function buildActiveJourneyJson(locationSharingEnabled: boolean) {
  return {
    journey_id: "jrn-loc-1",
    user_id: "sub-1",
    status: "ACTIVE",
    origin_label: "Office",
    destination_label: "Home",
    started_at: "2026-12-17T19:00:00Z",
    expected_arrival_at: "2026-12-17T20:00:00Z",
    checkin_interval_seconds: 900,
    grace_period_seconds: 180,
    next_checkin_due_at: "2026-12-17T19:15:00Z",
    current_checkin_id: "chk-1",
    escalation_level: 0,
    contact_ids: ["cnt-1"],
    location_sharing_enabled: locationSharingEnabled,
    share_expires_at: null,
    version: 1,
    created_at: "2026-12-17T19:00:00Z",
    updated_at: "2026-12-17T19:00:00Z",
    completed_at: null,
    cancelled_at: null,
  };
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function renderJourneyDetail() {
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
        <MemoryRouter initialEntries={["/journeys/jrn-loc-1"]}>
          <Routes>
            <Route path="/journeys/:id" element={<JourneyDetailPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    </AuthProvider>,
  );
}

describe("JourneyDetailPage location sharing & temporary share links", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("handles geolocation permission denied and position unavailable errors cleanly", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.endsWith("/events")) return Promise.resolve(jsonResponse({ items: [] }));
      if (url.endsWith("/notifications")) return Promise.resolve(jsonResponse({ items: [] }));
      if (url.endsWith("/dev/mock-notifications")) return Promise.resolve(jsonResponse({ items: [] }));
      if (url.endsWith("/shares")) return Promise.resolve(jsonResponse({ items: [] }));
      return Promise.resolve(jsonResponse(buildActiveJourneyJson(true)));
    });

    const getCurrentPosition = vi
      .fn()
      .mockImplementationOnce((_ok: PositionCallback, err: PositionErrorCallback) => {
        err({
          code: 1,
          message: "User denied Geolocation",
          PERMISSION_DENIED: 1,
          POSITION_UNAVAILABLE: 2,
          TIMEOUT: 3,
        });
      })
      .mockImplementationOnce((_ok: PositionCallback, err: PositionErrorCallback) => {
        err({
          code: 2,
          message: "Position unavailable",
          PERMISSION_DENIED: 1,
          POSITION_UNAVAILABLE: 2,
          TIMEOUT: 3,
        });
      });

    Object.defineProperty(navigator, "geolocation", {
      configurable: true,
      value: { getCurrentPosition },
    });

    renderJourneyDetail();

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Share Current Location" })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Share Current Location" }));
    await waitFor(() => {
      expect(screen.getByText(/Location permission was denied/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Share Current Location" }));
    await waitFor(() => {
      expect(screen.getByText(/Location signal is currently unavailable/i)).toBeInTheDocument();
    });
  });

  it("uploads location and creates & revokes a temporary share link", async () => {
    let sharesList = [] as Array<Record<string, unknown>>;

    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";

      if (url.endsWith("/location") && method === "POST") {
        return Promise.resolve(
          jsonResponse({
            accepted: true,
            received_at: "2026-12-17T19:01:00Z",
            expires_at_epoch: 1797620460,
          }),
        );
      }
      if (url.endsWith("/shares") && method === "POST") {
        const created = {
          share_id: "shr-1",
          journey_id: "jrn-loc-1",
          permissions: { include_location: true, include_destination: true },
          expires_at: "2026-12-17T20:00:00Z",
          revoked: false,
          created_at: "2026-12-17T19:01:00Z",
          last_accessed_at: null,
          token: "opaque-token-1234567890",
          share_path: "/share/opaque-token-1234567890",
        };
        sharesList = [created];
        return Promise.resolve(jsonResponse(created, 201));
      }
      if (url.includes("/shares/shr-1") && method === "DELETE") {
        const revoked = { ...sharesList[0], revoked: true };
        sharesList = [revoked];
        return Promise.resolve(jsonResponse(revoked));
      }
      if (url.endsWith("/shares") && method === "GET") {
        return Promise.resolve(jsonResponse({ items: sharesList }));
      }
      if (url.endsWith("/events")) return Promise.resolve(jsonResponse({ items: [] }));
      if (url.endsWith("/notifications")) return Promise.resolve(jsonResponse({ items: [] }));
      if (url.endsWith("/dev/mock-notifications")) return Promise.resolve(jsonResponse({ items: [] }));
      return Promise.resolve(jsonResponse(buildActiveJourneyJson(true)));
    });

    Object.defineProperty(navigator, "geolocation", {
      configurable: true,
      value: {
        getCurrentPosition: (ok: PositionCallback) =>
          ok({
            coords: {
              latitude: 12.9716,
              longitude: 77.5946,
              accuracy: 15,
              altitude: null,
              altitudeAccuracy: null,
              heading: null,
              speed: null,
              toJSON: () => ({}),
            },
            timestamp: Date.UTC(2026, 11, 17, 19, 1, 0),
            toJSON: () => ({}),
          } as GeolocationPosition),
      },
    });

    renderJourneyDetail();

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Share Current Location" })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Share Current Location" }));
    await waitFor(() => {
      expect(screen.getByText(/Last shared: 12\.97160, 77\.59460/)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("checkbox", { name: /Include live location/i }));
    fireEvent.click(screen.getByRole("button", { name: "Create Share Link" }));

    await waitFor(() => {
      expect(screen.getByText("One-Time Tracking Link Created")).toBeInTheDocument();
    });
    expect(screen.getByText(/\/share\/opaque-token-1234567890/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Revoke" }));
    await waitFor(() => {
      expect(screen.getByText("REVOKED")).toBeInTheDocument();
    });

    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/v1/journeys/jrn-loc-1/location"),
      expect.objectContaining({ method: "POST" }),
    );
  });
});
