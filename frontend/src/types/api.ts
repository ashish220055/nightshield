export interface ErrorEnvelope {
  error: {
    code: string;
    message: string;
    request_id: string;
    details?: Record<string, unknown>;
  };
}

export interface DependencyCheck {
  name: string;
  status: "ok" | "degraded";
  detail: string;
}

export interface LiveHealthResponse {
  status: "ok";
  service: string;
  environment: string;
  timestamp: string;
}

export interface ReadyHealthResponse {
  status: "ok" | "degraded";
  service: string;
  environment: string;
  timestamp: string;
  checks: DependencyCheck[];
}

export interface UserPreferences {
  reminder_lead_seconds: number;
  preferred_channel: "SMS" | "EMAIL";
}

export interface UserProfile {
  user_id: string;
  display_name: string;
  email: string | null;
  phone_e164: string | null;
  timezone: string;
  preferences: UserPreferences;
  active_journey_id: string | null;
  created_at: string;
  updated_at: string;
}
