import * as Crypto from "expo-crypto";
import { apiFetch } from "./apiClient";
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

export function generateIdempotencyKey(): string {
  return Crypto.randomUUID();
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

export function listJourneyNotifications(
  token: string,
  journeyId: string,
): Promise<NotificationHistoryResponse> {
  return apiFetch<NotificationHistoryResponse>(
    `/api/v1/journeys/${encodeURIComponent(journeyId)}/notifications`,
    { token },
  );
}

export function fetchMockNotifications(): Promise<{ items: MockNotificationMessage[] }> {
  return apiFetch<{ items: MockNotificationMessage[] }>("/api/v1/dev/mock-notifications");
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

export function startJourney(
  token: string,
  journeyId: string,
  idempotencyKey?: string,
): Promise<Journey> {
  return apiFetch<Journey>(`/api/v1/journeys/${encodeURIComponent(journeyId)}/start`, {
    method: "POST",
    token,
    headers: { "Idempotency-Key": idempotencyKey ?? generateIdempotencyKey() },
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

export function markSafeArrival(
  token: string,
  journeyId: string,
  idempotencyKey?: string,
): Promise<Journey> {
  return apiFetch<Journey>(`/api/v1/journeys/${encodeURIComponent(journeyId)}/safe-arrival`, {
    method: "POST",
    token,
    headers: { "Idempotency-Key": idempotencyKey ?? generateIdempotencyKey() },
  });
}

export function cancelJourney(
  token: string,
  journeyId: string,
  reason?: string,
  idempotencyKey?: string,
): Promise<Journey> {
  return apiFetch<Journey>(`/api/v1/journeys/${encodeURIComponent(journeyId)}/cancel`, {
    method: "POST",
    token,
    headers: { "Idempotency-Key": idempotencyKey ?? generateIdempotencyKey() },
    body: JSON.stringify(reason ? { reason } : {}),
  });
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
      body: JSON.stringify({ ...payload, source: payload.source ?? "ANDROID" }),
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
