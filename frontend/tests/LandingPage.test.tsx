import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LandingPage } from "../src/pages/LandingPage";

function renderLandingPage() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <LandingPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("LandingPage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders safety boundaries and healthy backend status", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          status: "ok",
          service: "nightshield-api",
          environment: "local",
          timestamp: "2026-12-17T18:00:00Z",
          checks: [
            {
              name: "notification_provider",
              status: "ok",
              detail: "Mock notification provider ready.",
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    renderLandingPage();

    expect(screen.getByText(/Privacy-first solo journey monitoring/i)).toBeInTheDocument();
    expect(screen.getByText(/No emergency services dispatch/i)).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText("Ready")).toBeInTheDocument();
    });
    expect(screen.getByText(/notification_provider/i)).toBeInTheDocument();
  });

  it("displays safe error state when backend is unavailable", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error: {
            code: "SERVICE_UNAVAILABLE",
            message: "Backend dependencies are degraded.",
            request_id: "req-1",
          },
        }),
        { status: 503, headers: { "Content-Type": "application/json" } },
      ),
    );

    renderLandingPage();

    await waitFor(() => {
      expect(screen.getByText("Unavailable")).toBeInTheDocument();
    });
    expect(screen.getByText(/SERVICE_UNAVAILABLE/i)).toBeInTheDocument();
  });
});
