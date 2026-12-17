import React from "react";
import { Platform } from "react-native";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react-native";
import { PushLifecycleBridge } from "../src/app/_layout";
import ActiveDashboardScreen from "../src/app/(tabs)/index";
import { AuthProvider } from "../src/context/AuthContext";
import type { AuthAdapter } from "../src/services/authService";
import {
  deregisterPushOnSignOut,
  isExpoGoRuntime,
  requestAndRegisterPushDevice,
  subscribePushTokenRefresh,
  syncLocalCheckInReminder,
} from "../src/services/pushNotifications";
import type { Journey } from "../src/types/api";

const mockPush = jest.fn();
const mockGetPermissions = jest.fn();
const mockRequestPermissions = jest.fn();
const mockGetDevicePushToken = jest.fn();
const mockGetAllScheduled = jest.fn();
const mockScheduleNotification = jest.fn();
const mockCancelScheduled = jest.fn();
const mockSetChannel = jest.fn();
const mockAddResponseListener = jest.fn(() => ({ remove: jest.fn() }));
let mockIsExpoGo = false;
let mockTokenListener: ((tok: { data: unknown }) => void) | null = null;

jest.mock("expo", () => ({
  ...jest.requireActual("expo"),
  isRunningInExpoGo: () => mockIsExpoGo,
}));

jest.mock("@react-native-community/netinfo", () => ({
  addEventListener: jest.fn(() => jest.fn()),
}));

jest.mock("expo-status-bar", () => ({
  StatusBar: () => null,
}));

jest.mock("expo-crypto", () => ({
  randomUUID: jest.fn(() => "sos-idem-1"),
}));

jest.mock("expo-secure-store", () => ({
  getItemAsync: jest.fn(async () => "device-uuid-999"),
  setItemAsync: jest.fn(async () => undefined),
  deleteItemAsync: jest.fn(async () => undefined),
}));

jest.mock("expo-constants", () => ({
  expoConfig: { version: "0.1.0" },
}));

jest.mock("expo-notifications", () => ({
  AndroidImportance: { HIGH: 4, DEFAULT: 3 },
  SchedulableTriggerInputTypes: { DATE: "date" },
  setNotificationHandler: jest.fn(),
  setNotificationChannelAsync: (...args: unknown[]) => mockSetChannel(...args),
  getPermissionsAsync: (...args: unknown[]) => mockGetPermissions(...args),
  requestPermissionsAsync: (...args: unknown[]) => mockRequestPermissions(...args),
  getDevicePushTokenAsync: (...args: unknown[]) => {
    if (mockIsExpoGo) {
      throw new Error("Android Push notifications removed in Expo Go");
    }
    return mockGetDevicePushToken(...args);
  },
  getAllScheduledNotificationsAsync: (...args: unknown[]) => mockGetAllScheduled(...args),
  scheduleNotificationAsync: (...args: unknown[]) => mockScheduleNotification(...args),
  cancelScheduledNotificationAsync: (...args: unknown[]) => mockCancelScheduled(...args),
  addNotificationResponseReceivedListener: () => mockAddResponseListener(),
  addPushTokenListener: jest.fn((cb: (tok: { data: unknown }) => void) => {
    if (mockIsExpoGo) {
      throw new Error("Android Push notifications removed in Expo Go");
    }
    mockTokenListener = cb;
    return { remove: jest.fn() };
  }),
}));

jest.mock("expo-router", () => ({
  router: { push: (...args: unknown[]) => mockPush(...args), replace: jest.fn() },
  Stack: Object.assign(({ children }: { children?: React.ReactNode }) => <>{children}</>, {
    Screen: () => null,
  }),
}));

function makeAdapter(): AuthAdapter {
  return {
    mode: "mock",
    getCurrentSession: async () => ({
      userId: "sub-sos",
      email: "asha@example.com",
      displayName: "Asha",
      idToken: "local.sos.token",
      expiresAtEpoch: Math.floor(Date.now() / 1000) + 3600,
      mode: "mock",
    }),
    signUp: jest.fn(),
    confirmSignUp: jest.fn(),
    signIn: jest.fn(),
    signOut: jest.fn(),
  };
}

function makeJourney(status: Journey["status"] = "ACTIVE", checkinId = "chk-1"): Journey {
  return {
    journey_id: "jrn-sos-m4",
    user_id: "sub-sos",
    status,
    origin_label: "Office",
    destination_label: "Home",
    started_at: "2026-12-17T20:00:00Z",
    expected_arrival_at: new Date(Date.now() + 3600_000).toISOString(),
    checkin_interval_seconds: 900,
    grace_period_seconds: 180,
    next_checkin_due_at: status === "ESCALATING" ? null : new Date(Date.now() + 600_000).toISOString(),
    current_checkin_id: checkinId,
    current_checkin: {
      checkin_id: checkinId,
      sequence: 1,
      status: "PENDING",
      due_at: new Date(Date.now() + 600_000).toISOString(),
      reminder_at: new Date(Date.now() + 480_000).toISOString(),
      confirmed_at: null,
    },
    escalation_level: status === "ESCALATING" ? 1 : 0,
    contact_ids: ["cnt-1"],
    location_sharing_enabled: false,
    share_expires_at: null,
    version: status === "ESCALATING" ? 2 : 1,
    created_at: "2026-12-17T20:00:00Z",
    updated_at: "2026-12-17T20:00:00Z",
    completed_at: null,
    cancelled_at: null,
  };
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("mobile SOS confirmation and remote/local notifications", () => {
  const originalOs = Platform.OS;

  beforeEach(() => {
    Platform.OS = "android";
    mockIsExpoGo = false;
    mockTokenListener = null;
    mockGetPermissions.mockClear().mockResolvedValue({ status: "granted" });
    mockRequestPermissions.mockClear().mockResolvedValue({ status: "granted" });
    mockGetDevicePushToken.mockClear().mockResolvedValue({ data: "fcm-device-token-abcdef123456" });
    mockGetAllScheduled.mockClear().mockResolvedValue([]);
    mockScheduleNotification.mockClear().mockResolvedValue("checkin-reminder-chk-1");
    mockCancelScheduled.mockClear().mockResolvedValue(undefined);
    mockSetChannel.mockClear().mockResolvedValue(undefined);
    mockAddResponseListener.mockClear();
  });

  afterEach(() => {
    Platform.OS = originalOs;
    jest.restoreAllMocks();
  });

  it("registers Android FCM push token, handles rotation & sign-out deregistration, and handles denied perms", async () => {
    const fetchMock = jest
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(
        jsonResponse({
          device_id: "device-uuid-999",
          platform: "ANDROID",
          enabled: true,
          updated_at: "2026-12-17T23:10:00Z",
        }),
      );

    const outcome = await requestAndRegisterPushDevice("jwt-1");
    expect(outcome.status).toBe("registered");
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/v1/me/devices"),
      expect.objectContaining({ method: "POST" }),
    );

    // Token refresh listener registers rotated token automatically.
    const unsub = subscribePushTokenRefresh("jwt-1");
    expect(mockTokenListener).not.toBeNull();
    mockTokenListener?.({ data: "fcm-rotated-token-xyz987654321" });
    await new Promise((r) => setTimeout(r, 15));
    expect(fetchMock).toHaveBeenCalledTimes(2);
    unsub();

    // Sign-out deregisters device endpoint.
    fetchMock.mockResolvedValueOnce(jsonResponse({ device_id: "device-uuid-999", deleted: true }));
    await deregisterPushOnSignOut("jwt-1");
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/v1/me/devices/device-uuid-999"),
      expect.objectContaining({ method: "DELETE" }),
    );

    // Denied notification permissions fall back gracefully.
    mockGetPermissions.mockResolvedValueOnce({ status: "undetermined" });
    mockRequestPermissions.mockResolvedValueOnce({ status: "denied" });
    const denied = await requestAndRegisterPushDevice("jwt-1");
    expect(denied.status).toBe("denied");
  });

  it("deduplicates local fallback reminders and cancels stale ones when journey ends", async () => {
    const active = makeJourney("ACTIVE", "chk-100");
    mockGetAllScheduled.mockResolvedValueOnce([]);
    await syncLocalCheckInReminder(active);
    expect(mockScheduleNotification).toHaveBeenCalledTimes(1);

    // Subsequent sync with same pending check-in avoids duplicate scheduling.
    mockGetAllScheduled.mockResolvedValueOnce([{ identifier: "checkin-reminder-chk-100" }]);
    await syncLocalCheckInReminder(active);
    expect(mockScheduleNotification).toHaveBeenCalledTimes(1);

    // Closing journey cancels pending local reminder.
    mockGetAllScheduled.mockResolvedValueOnce([{ identifier: "checkin-reminder-chk-100" }]);
    await syncLocalCheckInReminder(makeJourney("SAFE", "chk-100"));
    expect(mockCancelScheduled).toHaveBeenCalledWith("checkin-reminder-chk-100");
  });

  it("guards SOS behind two-step confirmation modal and supports false-alarm cancel", async () => {
    let journeyState = makeJourney("ACTIVE");

    const fetchMock = jest.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url.endsWith("/sos") && method === "POST") {
        journeyState = makeJourney("ESCALATING");
        return Promise.resolve(jsonResponse(journeyState));
      }
      if (url.endsWith("/cancel") && method === "POST") {
        journeyState = makeJourney("CANCELLED");
        return Promise.resolve(jsonResponse(journeyState));
      }
      return Promise.resolve(jsonResponse({ items: [journeyState], next_token: null }));
    });

    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { unmount } = await render(
      <QueryClientProvider client={client}>
        <AuthProvider adapter={makeAdapter()}>
          <ActiveDashboardScreen />
        </AuthProvider>
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Trigger SOS" })).toBeTruthy();
    });

    await fireEvent.press(screen.getByRole("button", { name: "Trigger SOS" }));
    expect(screen.getByText("Confirm Urgent SOS Alert")).toBeTruthy();
    expect(
      screen.getByText(/NightShield notifies your designated trusted contacts only/i),
    ).toBeTruthy();

    const sendBtn = screen.getByRole("button", { name: "Send SOS Alert Now" });
    expect(sendBtn).toBeDisabled();

    await fireEvent.press(screen.getByRole("checkbox"));
    expect(sendBtn).not.toBeDisabled();
    await fireEvent.press(sendBtn);

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Cancel False Alarm" })).toBeTruthy();
    });

    await fireEvent.press(screen.getByRole("button", { name: "Cancel False Alarm" }));
    await waitFor(() => {
      expect(screen.getByText("No Active Journey")).toBeTruthy();
    });

    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/v1/journeys/jrn-sos-m4/sos"),
      expect.objectContaining({
        method: "POST",
        headers: expect.objectContaining({ "Idempotency-Key": "sos-idem-1" }),
      }),
    );
    unmount();
    client.clear();
  });

  it("skips remote push APIs cleanly in Expo Go while keeping local reminders, auth, journey & SOS working", async () => {
    mockIsExpoGo = true;
    expect(isExpoGoRuntime()).toBe(true);

    const fetchMock = jest.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url.endsWith("/sos") && method === "POST") {
        return Promise.resolve(jsonResponse(makeJourney("ESCALATING")));
      }
      return Promise.resolve(jsonResponse({ items: [makeJourney("ACTIVE", "chk-expogo")], next_token: null }));
    });

    const outcome = await requestAndRegisterPushDevice("jwt-expogo");
    expect(outcome.status).toBe("unavailable");
    expect(outcome.message).toMatch(/Expo Go/i);
    expect(mockGetDevicePushToken).not.toHaveBeenCalled();

    // Must not throw or call addPushTokenListener when running inside Expo Go.
    const unsub = subscribePushTokenRefresh("jwt-expogo");
    expect(mockTokenListener).toBeNull();
    unsub();

    // Local check-in reminder scheduling continues working in Expo Go.
    await syncLocalCheckInReminder(makeJourney("ACTIVE", "chk-expogo"));
    expect(mockScheduleNotification).toHaveBeenCalledWith(
      expect.objectContaining({ identifier: "checkin-reminder-chk-expogo" }),
    );

    // PushLifecycleBridge + ActiveDashboardScreen boot cleanly and support SOS in Expo Go.
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { unmount } = await render(
      <QueryClientProvider client={client}>
        <AuthProvider adapter={makeAdapter()}>
          <PushLifecycleBridge />
          <ActiveDashboardScreen />
        </AuthProvider>
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Trigger SOS" })).toBeTruthy();
    });
    expect(mockAddResponseListener).toHaveBeenCalled();
    expect(fetchMock).not.toHaveBeenCalledWith(
      expect.stringContaining("/api/v1/me/devices"),
      expect.anything(),
    );

    await fireEvent.press(screen.getByRole("button", { name: "Trigger SOS" }));
    expect(screen.getByText("Confirm Urgent SOS Alert")).toBeTruthy();

    unmount();
    client.clear();
  });
});
