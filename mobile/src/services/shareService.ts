import { getPublicWebUrl } from "../config/env";
import { apiFetch } from "./apiClient";
import type {
  CreateShareRequest,
  CreateShareResponse,
  ShareListResponse,
  ShareSummary,
} from "../types/api";

export function createShare(
  token: string,
  journeyId: string,
  payload: CreateShareRequest,
): Promise<CreateShareResponse> {
  return apiFetch<CreateShareResponse>(
    `/api/v1/journeys/${encodeURIComponent(journeyId)}/shares`,
    {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    },
  );
}

export function listShares(token: string, journeyId: string): Promise<ShareListResponse> {
  return apiFetch<ShareListResponse>(
    `/api/v1/journeys/${encodeURIComponent(journeyId)}/shares`,
    { token },
  );
}

export function revokeShare(
  token: string,
  journeyId: string,
  shareId: string,
): Promise<ShareSummary> {
  return apiFetch<ShareSummary>(
    `/api/v1/journeys/${encodeURIComponent(journeyId)}/shares/${encodeURIComponent(shareId)}`,
    {
      method: "DELETE",
      token,
    },
  );
}

export function buildPublicShareUrl(sharePath: string): string {
  const base = getPublicWebUrl().replace(/\/$/, "");
  const normalizedPath = sharePath.startsWith("/") ? sharePath : `/${sharePath}`;
  return `${base}${normalizedPath}`;
}
