import { apiFetch } from "./apiClient";
import type { UpdateMeRequest, UserProfile } from "../types/api";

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
