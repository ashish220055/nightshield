import { getApiBaseUrl, getAuthConfig } from "../src/config/env";
import { evaluateJourneyRisk } from "../src/domain/riskIndicators";
import { ApiError, apiFetch, buildApiUrl, setUnauthorizedListener } from "../src/services/apiClient";
import type { Journey, JourneyStatus } from "../src/types/api";

function makeJourney(status: JourneyStatus, overrides: Partial<Journey> = {}): Journey {
  return {
    journey_id: "jrn-m1",
    user_id: "sub-1",
    status,
    origin_label: "Office",
    destination_label: "Home",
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

describe("mobile env and apiClient", () => {
  afterEach(() => {
    jest.restoreAllMocks();
    setUnauthorizedListener(null);
  });

  it("builds normalized API URLs and defaults safely", () => {
    expect(getApiBaseUrl()).toBe("http://127.0.0.1:8000");
    expect(buildApiUrl("/api/v1/health/ready", "https://api.example.com/")).toBe(
      "https://api.example.com/api/v1/health/ready",
    );
    expect(getAuthConfig().mode).toBe("mock");
  });

  it("attaches bearer header and triggers unauthorized callback on 401", async () => {
    const onUnauthorized = jest.fn();
    setUnauthorizedListener(onUnauthorized);

    const fetchSpy = jest.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error: {
            code: "UNAUTHORIZED",
            message: "Token expired.",
            request_id: "req-1",
          },
        }),
        { status: 401, headers: { "Content-Type": "application/json" } },
      ),
    );

    await expect(
      apiFetch("/api/v1/me", { token: "jwt-123", baseUrl: "http://127.0.0.1:8000" }),
    ).rejects.toMatchObject({
      name: "ApiError",
      status: 401,
      code: "UNAUTHORIZED",
      message: "Token expired.",
    } satisfies Partial<ApiError>);

    expect(fetchSpy).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/api/v1/me",
      expect.objectContaining({
        headers: expect.objectContaining({
          Authorization: "Bearer jwt-123",
        }),
      }),
    );
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });
});

describe("mobile evaluateJourneyRisk", () => {
  it("evaluates LOW, ELEVATED, and HIGH states deterministically", () => {
    const nowMs = Date.parse("2026-12-17T20:05:00Z");

    expect(evaluateJourneyRisk(makeJourney("ACTIVE"), { nowMs }).level).toBe("LOW");
    expect(
      evaluateJourneyRisk(makeJourney("ACTIVE", { location_sharing_enabled: true }), {
        isLocationStale: true,
        nowMs,
      }).level,
    ).toBe("ELEVATED");
    expect(evaluateJourneyRisk(makeJourney("OVERDUE"), { nowMs }).level).toBe("ELEVATED");
    expect(evaluateJourneyRisk(makeJourney("ESCALATING"), { nowMs }).level).toBe("HIGH");
  });
});
