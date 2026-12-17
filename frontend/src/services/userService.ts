import type { UserProfile } from "../types/api";
import { apiFetch } from "./apiClient";

export function fetchMe(token: string): Promise<UserProfile> {
  return apiFetch<UserProfile>("/api/v1/me", { token });
}
