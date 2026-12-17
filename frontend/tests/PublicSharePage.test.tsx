import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PublicSharePage } from "../src/pages/PublicSharePage";

function renderPublicShare(initialPath = "/share/test-share-token-123456") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[initialPath]}>
        <Routes>
          <Route path="/share/:token" element={<PublicSharePage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("PublicSharePage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders allowlisted live location and calm status message", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          status: "ACTIVE",
          status_message: "Journey is active and check-ins are up to date.",
          destination_label: "Indiranagar",
          started_at: "2026-12-17T19:00:00Z",
          expected_arrival_at: "2026-12-17T20:00:00Z",
          next_checkin_due_at: "2026-12-17T19:15:00Z",
          last_updated_at: "2026-12-17T19:02:00Z",
          location: {
            latitude: 12.9716,
            longitude: 77.5946,
            accuracy_meters: 12.4,
            recorded_at: "2026-12-17T19:02:00Z",
            received_at: "2026-12-17T19:02:01Z",
            is_stale: false,
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    renderPublicShare();

    await waitFor(() => {
      expect(screen.getByText(/Journey to Indiranagar/i)).toBeInTheDocument();
    });
    expect(screen.getByText("Live")).toBeInTheDocument();
    expect(screen.getByText(/12\.97160, 77\.59460/)).toBeInTheDocument();
    expect(screen.getByText(/12m/)).toBeInTheDocument();
  });

  it("highlights stale location clearly when is_stale is true", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          status: "OVERDUE",
          status_message: "Traveller missed a scheduled check-in.",
          destination_label: null,
          started_at: "2026-12-17T19:00:00Z",
          expected_arrival_at: "2026-12-17T20:00:00Z",
          next_checkin_due_at: "2026-12-17T19:15:00Z",
          last_updated_at: "2026-12-17T19:16:00Z",
          location: {
            latitude: 12.9716,
            longitude: 77.5946,
            accuracy_meters: 28,
            recorded_at: "2026-12-17T19:02:00Z",
            received_at: "2026-12-17T19:02:01Z",
            is_stale: true,
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    renderPublicShare();

    await waitFor(() => {
      expect(screen.getByText("Stale (>3m old)")).toBeInTheDocument();
    });
    expect(screen.getByText("Active Safety Journey")).toBeInTheDocument();
  });

  it("shows clear message when share link is expired or revoked (404)", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error: { code: "NOT_FOUND", message: "Share link not found or expired." },
        }),
        { status: 404, headers: { "Content-Type": "application/json" } },
      ),
    );

    renderPublicShare();

    await waitFor(() => {
      expect(screen.getByText("Share Link Unavailable")).toBeInTheDocument();
    });
    expect(screen.getByText(/expired, been revoked by the traveller/i)).toBeInTheDocument();
  });
});
