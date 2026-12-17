export type AuthMode = "mock" | "cognito";

export interface AuthConfig {
  mode: AuthMode;
  userPoolId: string;
  clientId: string;
}

export function getApiBaseUrl(): string {
  const raw = process.env.EXPO_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000";
  return raw.replace(/\/$/, "");
}

export function getPublicWebUrl(): string {
  const raw = process.env.EXPO_PUBLIC_PUBLIC_WEB_URL ?? "http://127.0.0.1:5173";
  return raw.replace(/\/$/, "");
}

export function getAuthConfig(): AuthConfig {
  const rawMode = process.env.EXPO_PUBLIC_AUTH_MODE ?? "mock";
  const userPoolId = process.env.EXPO_PUBLIC_COGNITO_USER_POOL_ID ?? "";
  const clientId = process.env.EXPO_PUBLIC_COGNITO_CLIENT_ID ?? "";
  const mode: AuthMode =
    rawMode === "cognito" && Boolean(userPoolId) && Boolean(clientId) ? "cognito" : "mock";
  return { mode, userPoolId, clientId };
}
