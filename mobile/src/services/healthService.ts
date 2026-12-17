import { apiFetch } from "./apiClient";
import type { HealthResponse } from "../types/api";

export function fetchReadiness(): Promise<HealthResponse> {
  return apiFetch<HealthResponse>("/api/v1/health/ready");
}
