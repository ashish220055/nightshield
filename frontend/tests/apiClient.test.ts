import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch, buildApiUrl } from "../src/services/apiClient";

describe("apiClient", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("normalizes relative API paths", () => {
    expect(buildApiUrl("api/v1/health/live")).toBe("/api/v1/health/live");
    expect(buildApiUrl("/api/v1/health/live")).toBe("/api/v1/health/live");
  });

  it("throws ApiError with code and requestId from error envelope", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error: {
            code: "VALIDATION_ERROR",
            message: "Invalid input.",
            request_id: "req-42",
          },
        }),
        { status: 422, headers: { "Content-Type": "application/json" } },
      ),
    );

    await expect(apiFetch("/api/v1/test")).rejects.toMatchObject({
      name: "ApiError",
      status: 422,
      code: "VALIDATION_ERROR",
      requestId: "req-42",
      message: "Invalid input.",
    } satisfies Partial<ApiError>);
  });

  it("throws NETWORK_ERROR when fetch rejects", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new TypeError("Failed to fetch"));

    await expect(apiFetch("/api/v1/health/live")).rejects.toMatchObject({
      status: 0,
      code: "NETWORK_ERROR",
    });
  });
});
