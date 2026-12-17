import type { LiveHealthResponse, ReadyHealthResponse } from "../types/api";
import { apiFetch } from "./apiClient";

export function fetchLiveHealth(): Promise<LiveHealthResponse> {
  return apiFetch<LiveHealthResponse>("/api/v1/health/live");
}

export function fetchReadyHealth(): Promise<ReadyHealthResponse> {
  return apiFetch<ReadyHealthResponse>("/api/v1/health/ready");
}
