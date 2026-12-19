import React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react-native";
import ContactsScreen from "../src/app/(tabs)/contacts";
import ActiveDashboardScreen from "../src/app/(tabs)/index";
import JourneysScreen from "../src/app/(tabs)/journeys";
import JourneyDetailScreen from "../src/app/journey/[id]";
import { AuthProvider } from "../src/context/AuthContext";
import type { AuthAdapter } from "../src/services/authService";
import type { Journey } from "../src/types/api";

const mockPush = jest.fn();
const mockReplace = jest.fn();

jest.mock("expo-crypto", () => ({
  randomUUID: jest.fn(() => "idem-mobile-1"),
}));

jest.mock("expo-secure-store", () => ({
  getItemAsync: jest.fn(async () => null),
  setItemAsync: jest.fn(async () => undefined),
  deleteItemAsync: jest.fn(async () => undefined),
}));

jest.mock("expo-router", () => ({
  router: {
    push: (...args: unknown[]) => mockPush(...args),
    replace: (...args: unknown[]) => mockReplace(...args),
  },
  useLocalSearchParams: () => ({ id: "jrn-m3-1" }),
}));

function makeSignedInAdapter(): AuthAdapter {
  return {
    mode: "mock",
    getCurrentSession: async () => ({
      userId: "sub-m3",
      email: "asha@example.com",
      displayName: "Asha",
      idToken: "local.mobile.token",
      expiresAtEpoch: Math.floor(Date.now() / 1000) + 3600,
      mode: "mock",
    }),
    signUp: jest.fn(),
    confirmSignUp: jest.fn(),
    signIn: jest.fn(),
    signOut: jest.fn(),
  };
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function activeJourneySample(overrides: Partial<Journey> = {}): Journey {
  return {
    journey_id: "jrn-m3-1",
    user_id: "sub-m3",
    status: "ACTIVE",
    origin_label: "Office",
    destination_label: "Indiranagar Home",
    started_at: "2026-12-17T20:00:00Z",
    expected_arrival_at: new Date(Date.now() + 3600_000).toISOString(),
    checkin_interval_seconds: 900,
    grace_period_seconds: 180,
    next_checkin_due_at: new Date(Date.now() + 600_000).toISOString(),
    current_checkin_id: "chk-1",
    current_checkin: {
      checkin_id: "chk-1",
      sequence: 1,
      status: "PENDING",
      due_at: new Date(Date.now() + 600_000).toISOString(),
      reminder_at: new Date(Date.now() + 480_000).toISOString(),
      confirmed_at: null,
    },
    escalation_level: 0,
    contact_ids: ["cnt-1"],
    location_sharing_enabled: false,
    share_expires_at: null,
    version: 1,
    created_at: "2026-12-17T20:00:00Z",
    updated_at: "2026-12-17T20:00:00Z",
    completed_at: null,
    cancelled_at: null,
    ...overrides,
  };
}

describe("mobile journeys, contacts, check-ins, and Web sync", () => {
  beforeEach(() => {
    mockPush.mockClear();
    mockReplace.mockClear();
  });

  afterEach(() => {
    jest.restoreAllMocks();
  });

  it("adds and verifies a trusted contact with Demo OTP", async () => {
    let contactStatus: "PENDING" | "VERIFIED" = "PENDING";
    let items: Record<string, unknown>[] = [];

    jest.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";

      if (url.endsWith("/contacts") && method === "POST") {
        const created = {
          contact_id: "cnt-1",
          name: "Priya",
          email: "priya@example.com",
          phone_e164: null,
          relationship: "Sister",
          verification_status: contactStatus,
          verified_at: null,
          notification_channels: ["EMAIL"],
          created_at: "2026-12-17T20:00:00Z",
        };
        items = [created];
        return Promise.resolve(jsonResponse(created, 201));
      }
      if (url.includes("/contacts/cnt-1/verify") && method === "POST") {
        contactStatus = "VERIFIED";
        items = [{ ...items[0], verification_status: "VERIFIED" }];
        return Promise.resolve(jsonResponse(items[0]));
      }
      if (url.endsWith("/dev/mock-verifications")) {
        return Promise.resolve(
          jsonResponse({
            items:
              items.length > 0
                ? [
                    {
                      challenge_id: "chl-1",
                      contact_id: "cnt-1",
                      channel: "EMAIL",
                      destination_masked: "pr***@example.com",
                      code: "778899",
                    },
                  ]
                : [],
          }),
        );
      }
      if (url.endsWith("/contacts/invites") && method === "GET") {
        return Promise.resolve(jsonResponse({ items: [] }));
      }
      return Promise.resolve(jsonResponse({ items }));
    });

    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    await render(
      <QueryClientProvider client={client}>
        <AuthProvider adapter={makeSignedInAdapter()}>
          <ContactsScreen />
        </AuthProvider>
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("No trusted contacts added yet.")).toBeTruthy();
    });

    await fireEvent.changeText(screen.getByPlaceholderText("Priya"), "Priya");
    await fireEvent.changeText(screen.getByPlaceholderText("priya@example.com"), "priya@example.com");
    await fireEvent.press(screen.getByRole("button", { name: "Add & Send OTP" }));

    await waitFor(() => {
      expect(screen.getByText("PENDING")).toBeTruthy();
    });

    await fireEvent.changeText(screen.getByPlaceholderText("6-digit OTP"), "778899");
    await fireEvent.press(screen.getByText("Verify"));

    await waitFor(() => {
      expect(screen.getByText("VERIFIED")).toBeTruthy();
    });
  });

  it("creates an active journey with Idempotency-Key from verified contacts", async () => {
    const fetchMock = jest.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url.includes("/contacts")) {
        return Promise.resolve(
          jsonResponse({
            items: [
              {
                contact_id: "cnt-1",
                name: "Priya",
                email: "priya@example.com",
                phone_e164: null,
                relationship: "Sister",
                verification_status: "VERIFIED",
                verified_at: "2026-12-17T19:55:00Z",
                notification_channels: ["EMAIL"],
                created_at: "2026-12-17T19:50:00Z",
              },
            ],
          }),
        );
      }
      if (url.endsWith("/journeys") && method === "POST") {
        return Promise.resolve(jsonResponse(activeJourneySample(), 201));
      }
      return Promise.resolve(jsonResponse({ items: [], next_token: null }));
    });

    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    await render(
      <QueryClientProvider client={client}>
        <AuthProvider adapter={makeSignedInAdapter()}>
          <JourneysScreen />
        </AuthProvider>
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("Priya")).toBeTruthy();
    });

    await fireEvent.changeText(
      screen.getByPlaceholderText("Home - Indiranagar"),
      "Indiranagar Home",
    );
    await fireEvent.press(screen.getByText("Priya"));
    await fireEvent.press(screen.getByRole("button", { name: "Create Journey" }));

    await waitFor(() => {
      expect(mockReplace).toHaveBeenCalledWith("/(tabs)");
    });

    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/v1/journeys"),
      expect.objectContaining({
        method: "POST",
        headers: expect.objectContaining({ "Idempotency-Key": "idem-mobile-1" }),
      }),
    );
  });

  it("confirms check-in on ActiveDashboardScreen and reconciles 409 Web state drift", async () => {
    let journeyState: Journey = activeJourneySample();

    jest.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";

      if (url.includes("/check-ins") && method === "POST") {
        journeyState = activeJourneySample({
          version: 2,
          current_checkin_id: "chk-2",
          current_checkin: {
            checkin_id: "chk-2",
            sequence: 2,
            status: "PENDING",
            due_at: new Date(Date.now() + 900_000).toISOString(),
            reminder_at: new Date(Date.now() + 780_000).toISOString(),
            confirmed_at: null,
          },
        });
        return Promise.resolve(jsonResponse(journeyState));
      }
      if (url.includes("/safe-arrival") && method === "POST") {
        // Simulate journey already marked SAFE on the Web app -> 409 triggers refetch sync!
        journeyState = activeJourneySample({
          status: "SAFE",
          version: 3,
          completed_at: "2026-12-17T20:10:00Z",
        });
        return Promise.resolve(
          jsonResponse(
            { error: { code: "INVALID_STATE_TRANSITION", message: "Already marked SAFE on Web." } },
            409,
          ),
        );
      }
      return Promise.resolve(jsonResponse({ items: [journeyState], next_token: null }));
    });

    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    await render(
      <QueryClientProvider client={client}>
        <AuthProvider adapter={makeSignedInAdapter()}>
          <ActiveDashboardScreen />
        </AuthProvider>
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("Indiranagar Home")).toBeTruthy();
    });
    expect(screen.getByText("NEXT CHECK-IN #1")).toBeTruthy();

    await fireEvent.press(screen.getByRole("button", { name: "Confirm Check-In" }));
    await waitFor(() => {
      expect(screen.getByText("NEXT CHECK-IN #2")).toBeTruthy();
    });

    await fireEvent.press(screen.getByRole("button", { name: "Mark Safe Arrival" }));
    await waitFor(() => {
      expect(screen.getByText("No Active Journey")).toBeTruthy();
    });
  });

  it("renders JourneyDetailScreen timeline events and demo notifications", async () => {
    jest.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.endsWith("/events")) {
        return Promise.resolve(
          jsonResponse({
            items: [
              {
                event_id: "evt-1",
                event_type: "JOURNEY_STARTED",
                actor_type: "TRAVELLER",
                summary: "Journey created and started.",
                metadata: {},
                occurred_at: "2026-12-17T20:00:00Z",
              },
            ],
          }),
        );
      }
      if (url.endsWith("/notifications")) {
        return Promise.resolve(
          jsonResponse({
            items: [
              {
                notification_id: "ntf-1",
                journey_id: "jrn-m3-1",
                event_id: "evt-1",
                recipient_contact_id: "cnt-1",
                channel: "EMAIL",
                template_key: "ESCALATION_MISSED_CHECKIN",
                status: "SENT",
                attempt_count: 1,
                provider_message_id: "mock-1",
                last_error_code: null,
                created_at: "2026-12-17T20:05:00Z",
                updated_at: "2026-12-17T20:05:01Z",
              },
            ],
          }),
        );
      }
      if (url.endsWith("/dev/mock-notifications")) {
        return Promise.resolve(
          jsonResponse({
            items: [
              {
                notification_id: "ntf-1",
                journey_id: "jrn-m3-1",
                channel: "EMAIL",
                template_key: "ESCALATION_MISSED_CHECKIN",
                message_text: "Asha missed a check-in on trip to Indiranagar Home.",
              },
            ],
          }),
        );
      }
      return Promise.resolve(jsonResponse(activeJourneySample()));
    });

    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    await render(
      <QueryClientProvider client={client}>
        <AuthProvider adapter={makeSignedInAdapter()}>
          <JourneyDetailScreen />
        </AuthProvider>
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("JOURNEY_STARTED")).toBeTruthy();
    });
    expect(screen.getByText(/ESCALATION_MISSED_CHECKIN/)).toBeTruthy();
    expect(screen.getByText(/Asha missed a check-in/i)).toBeTruthy();
  });
});
