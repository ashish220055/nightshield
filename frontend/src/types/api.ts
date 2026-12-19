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

export interface UpdateMeRequest {
  display_name?: string;
  phone_e164?: string | null;
  timezone?: string;
  preferences?: UserPreferences;
}

export type NotificationChannel = "SMS" | "EMAIL" | "PUSH";
export type VerificationStatus = "PENDING" | "VERIFIED" | "REVOKED";

export interface TrustedContact {
  contact_id: string;
  name: string;
  phone_e164: string | null;
  email: string | null;
  relationship: string | null;
  verification_status: VerificationStatus;
  verified_at: string | null;
  notification_channels: NotificationChannel[];
  app_push_linked?: boolean;
  created_at: string;
  updated_at: string;
}

export interface IncomingContactInvite {
  owner_user_id: string;
  contact_id: string;
  traveller_display_name: string;
  relationship: string | null;
  verification_status: VerificationStatus;
  notification_channels: NotificationChannel[];
  app_push_linked: boolean;
  created_at: string;
}

export interface IncomingContactInviteListResponse {
  items: IncomingContactInvite[];
}

export interface ContactListResponse {
  items: TrustedContact[];
}

export interface CreateContactRequest {
  name: string;
  phone_e164?: string | null;
  email?: string | null;
  relationship?: string | null;
  notification_channels: NotificationChannel[];
}

export interface MockVerificationChallenge {
  challenge_id: string;
  contact_id: string;
  channel: string;
  destination_masked: string;
  code: string;
}

export type JourneyStatus =
  | "DRAFT"
  | "ACTIVE"
  | "OVERDUE"
  | "ESCALATING"
  | "SAFE"
  | "CANCELLED"
  | "EXPIRED";

export type CheckInStatus = "PENDING" | "CONFIRMED" | "MISSED" | "CANCELLED";

export interface CurrentCheckInSummary {
  checkin_id: string;
  sequence: number;
  status: CheckInStatus;
  due_at: string;
  reminder_at: string;
  confirmed_at: string | null;
}

export interface Journey {
  journey_id: string;
  user_id: string;
  status: JourneyStatus;
  origin_label: string | null;
  destination_label: string;
  started_at: string | null;
  expected_arrival_at: string;
  checkin_interval_seconds: number;
  grace_period_seconds: number;
  next_checkin_due_at: string | null;
  current_checkin_id: string | null;
  current_checkin?: CurrentCheckInSummary | null;
  escalation_level: number;
  contact_ids: string[];
  location_sharing_enabled: boolean;
  share_expires_at: string | null;
  version: number;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
  cancelled_at: string | null;
}

export interface JourneyListResponse {
  items: Journey[];
  next_token: string | null;
}

export interface CreateJourneyRequest {
  origin_label?: string | null;
  destination_label: string;
  expected_arrival_at: string;
  checkin_interval_seconds: number;
  grace_period_seconds: number;
  contact_ids: string[];
  location_sharing_enabled: boolean;
  start_immediately: boolean;
}

export interface JourneyEvent {
  event_id: string;
  event_type: string;
  actor_type: string;
  summary: string;
  metadata: Record<string, unknown>;
  occurred_at: string;
}

export interface JourneyEventListResponse {
  items: JourneyEvent[];
}

export type OutboxStatus = "PENDING" | "SENDING" | "SENT" | "FAILED";

export interface NotificationHistoryItem {
  notification_id: string;
  journey_id: string;
  event_id: string;
  recipient_contact_id: string;
  channel: NotificationChannel;
  template_key: string;
  status: OutboxStatus;
  attempt_count: number;
  provider_message_id: string | null;
  last_error_code: string | null;
  created_at: string;
  updated_at: string;
}

export interface NotificationHistoryResponse {
  items: NotificationHistoryItem[];
}

export interface MockNotificationMessage {
  notification_id: string;
  journey_id: string;
  channel: string;
  template_key: string;
  message_text: string;
}

export interface SubmitLocationRequest {
  latitude: number;
  longitude: number;
  accuracy_meters: number;
  recorded_at: string;
}

export interface LocationUpdateResponse {
  accepted: boolean;
  received_at: string;
  expires_at_epoch: number;
}

export interface PublicLocationView {
  latitude: number;
  longitude: number;
  accuracy_meters: number;
  recorded_at: string;
  received_at: string;
  is_stale: boolean;
}

export interface SharePermissions {
  include_location: boolean;
  include_destination: boolean;
}

export interface CreateShareRequest {
  expires_in_seconds: number;
  include_location: boolean;
  include_destination: boolean;
}

export interface ShareSummary {
  share_id: string;
  journey_id: string;
  permissions: SharePermissions;
  expires_at: string;
  revoked: boolean;
  created_at: string;
  last_accessed_at: string | null;
}

export interface CreateShareResponse extends ShareSummary {
  token: string;
  share_path: string;
}

export interface ShareListResponse {
  items: ShareSummary[];
}

export interface PublicShareData {
  status: JourneyStatus;
  status_message: string;
  destination_label: string | null;
  started_at: string | null;
  expected_arrival_at: string;
  next_checkin_due_at: string | null;
  last_updated_at: string;
  location: PublicLocationView | null;
}

export interface TriggerSosRequest {
  confirmed: boolean;
  note?: string | null;
}
