import type { UpdateMeRequest, UserProfile } from "../types/api";
import { apiFetch } from "./apiClient";

export function fetchMe(token: string): Promise<UserProfile> {
  return apiFetch<UserProfile>("/api/v1/me", { token });
}

export function updateMe(token: string, payload: UpdateMeRequest): Promise<UserProfile> {
  return apiFetch<UserProfile>("/api/v1/me", {
    method: "PATCH",
    token,
    body: JSON.stringify(payload),
  });
}
