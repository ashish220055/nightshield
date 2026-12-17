import { getApiBaseUrl } from "../config/env";
import type { ErrorEnvelope } from "../types/api";

export class ApiError extends Error {
  public readonly status: number;
  public readonly code: string;
  public readonly requestId?: string;

  constructor(message: string, status: number, code = "API_ERROR", requestId?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
  }
}

type UnauthorizedListener = () => void;
let unauthorizedListener: UnauthorizedListener | null = null;

export function setUnauthorizedListener(listener: UnauthorizedListener | null): void {
  unauthorizedListener = listener;
}

export function buildApiUrl(path: string, baseUrl = getApiBaseUrl()): string {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return `${baseUrl.replace(/\/$/, "")}${normalizedPath}`;
}

export interface ApiFetchOptions extends RequestInit {
  token?: string;
  baseUrl?: string;
}

export async function apiFetch<T>(path: string, init?: ApiFetchOptions): Promise<T> {
  const { token, baseUrl, headers: customHeaders, ...restInit } = init ?? {};
  let response: Response;
  try {
    response = await fetch(buildApiUrl(path, baseUrl), {
      ...restInit,
      headers: {
        Accept: "application/json",
        ...(restInit.body ? { "Content-Type": "application/json" } : {}),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...customHeaders,
      },
    });
  } catch {
    throw new ApiError("Unable to reach the NightShield API.", 0, "NETWORK_ERROR");
  }

  const text = await response.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text) as unknown;
    } catch {
      parsed = null;
    }
  }

  if (!response.ok) {
    if (response.status === 401 && unauthorizedListener) {
      unauthorizedListener();
    }
    const envelope = parsed as Partial<ErrorEnvelope> | null;
    if (envelope?.error?.message) {
      throw new ApiError(
        envelope.error.message,
        response.status,
        envelope.error.code ?? "API_ERROR",
        envelope.error.request_id,
      );
    }
    throw new ApiError(`Request failed with status ${response.status}.`, response.status);
  }

  return parsed as T;
}
