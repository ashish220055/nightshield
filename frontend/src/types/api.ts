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
