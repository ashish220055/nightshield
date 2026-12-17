import type {
  CreateJourneyRequest,
  Journey,
  JourneyEventListResponse,
  JourneyListResponse,
  LocationUpdateResponse,
  MockNotificationMessage,
  NotificationHistoryResponse,
  SubmitLocationRequest,
  TriggerSosRequest,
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

export function listJourneyNotifications(
  token: string,
  journeyId: string,
): Promise<NotificationHistoryResponse> {
  return apiFetch<NotificationHistoryResponse>(
    `/api/v1/journeys/${encodeURIComponent(journeyId)}/notifications`,
    { token },
  );
}

export function simulateLocalEscalation(
  token: string,
  journeyId: string,
): Promise<{
  processed: boolean;
  stale_ignored: boolean;
  journey_status?: string;
  escalation_level?: number;
  notifications_queued?: number;
}> {
  return apiFetch<{
    processed: boolean;
    stale_ignored: boolean;
    journey_status?: string;
    escalation_level?: number;
    notifications_queued?: number;
  }>("/api/v1/dev/simulate-escalation", {
    method: "POST",
    token,
    body: JSON.stringify({ journey_id: journeyId }),
  });
}

export function fetchMockNotifications(): Promise<{ items: MockNotificationMessage[] }> {
  return apiFetch<{ items: MockNotificationMessage[] }>("/api/v1/dev/mock-notifications");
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

export function submitJourneyLocation(
  token: string,
  journeyId: string,
  payload: SubmitLocationRequest,
): Promise<LocationUpdateResponse> {
  return apiFetch<LocationUpdateResponse>(
    `/api/v1/journeys/${encodeURIComponent(journeyId)}/location`,
    {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    },
  );
}

export function updateLocationConsent(
  token: string,
  journeyId: string,
  enabled: boolean,
): Promise<Journey> {
  return apiFetch<Journey>(
    `/api/v1/journeys/${encodeURIComponent(journeyId)}/location-consent`,
    {
      method: "PATCH",
      token,
      body: JSON.stringify({ enabled }),
    },
  );
}

export function triggerSos(
  token: string,
  journeyId: string,
  payload: TriggerSosRequest,
  idempotencyKey?: string,
): Promise<Journey> {
  return apiFetch<Journey>(`/api/v1/journeys/${encodeURIComponent(journeyId)}/sos`, {
    method: "POST",
    token,
    headers: { "Idempotency-Key": idempotencyKey ?? generateIdempotencyKey() },
    body: JSON.stringify(payload),
  });
}
