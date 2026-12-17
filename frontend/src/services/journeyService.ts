import type {
  CreateJourneyRequest,
  Journey,
  JourneyEventListResponse,
  JourneyListResponse,
} from "../types/api";
import { apiFetch } from "./apiClient";

export function generateIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `idem-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export function listJourneys(token: string, limit = 20): Promise<JourneyListResponse> {
  return apiFetch<JourneyListResponse>(`/api/v1/journeys?limit=${limit}`, { token });
}

export function getJourney(token: string, journeyId: string): Promise<Journey> {
  return apiFetch<Journey>(`/api/v1/journeys/${encodeURIComponent(journeyId)}`, { token });
}

export function listJourneyEvents(
  token: string,
  journeyId: string,
): Promise<JourneyEventListResponse> {
  return apiFetch<JourneyEventListResponse>(
    `/api/v1/journeys/${encodeURIComponent(journeyId)}/events`,
    { token },
  );
}

export function createJourney(
  token: string,
  payload: CreateJourneyRequest,
  idempotencyKey: string,
): Promise<Journey> {
  return apiFetch<Journey>("/api/v1/journeys", {
    method: "POST",
    token,
    headers: { "Idempotency-Key": idempotencyKey },
    body: JSON.stringify(payload),
  });
}

export function startJourney(token: string, journeyId: string): Promise<Journey> {
  return apiFetch<Journey>(`/api/v1/journeys/${encodeURIComponent(journeyId)}/start`, {
    method: "POST",
    token,
    headers: { "Idempotency-Key": generateIdempotencyKey() },
  });
}

export function confirmCheckIn(
  token: string,
  journeyId: string,
  checkinId?: string,
): Promise<Journey> {
  return apiFetch<Journey>(`/api/v1/journeys/${encodeURIComponent(journeyId)}/check-ins`, {
    method: "POST",
    token,
    body: JSON.stringify(checkinId ? { checkin_id: checkinId } : {}),
  });
}

export function simulateLocalDeadline(
  token: string,
  journeyId: string,
): Promise<{ processed: boolean; stale_ignored: boolean; journey_status?: string }> {
  return apiFetch<{ processed: boolean; stale_ignored: boolean; journey_status?: string }>(
    "/api/v1/dev/simulate-deadline",
    {
      method: "POST",
      token,
      body: JSON.stringify({ journey_id: journeyId }),
    },
  );
}

export function markSafeArrival(token: string, journeyId: string): Promise<Journey> {
  return apiFetch<Journey>(`/api/v1/journeys/${encodeURIComponent(journeyId)}/safe-arrival`, {
    method: "POST",
    token,
    headers: { "Idempotency-Key": generateIdempotencyKey() },
  });
}

export function cancelJourney(
  token: string,
  journeyId: string,
  reason?: string,
): Promise<Journey> {
  return apiFetch<Journey>(`/api/v1/journeys/${encodeURIComponent(journeyId)}/cancel`, {
    method: "POST",
    token,
    headers: { "Idempotency-Key": generateIdempotencyKey() },
    body: JSON.stringify(reason ? { reason } : {}),
  });
}
