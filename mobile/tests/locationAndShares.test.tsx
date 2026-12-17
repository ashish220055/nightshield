import React from "react";
import { Platform, Share } from "react-native";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react-native";
import { LocationSharingPanel } from "../src/components/LocationSharingPanel";
import { TemporarySharePanel } from "../src/components/TemporarySharePanel";
import { formatLocationFreshness } from "../src/hooks/useMobileLocationSharing";
import {
  handleBackgroundLocationBatch,
  NIGHTSHIELD_BACKGROUND_LOCATION_TASK,
  requestTwoStageLocationPermissions,
  startLocationTrackingSession,
  stopBackgroundTracking,
} from "../src/services/locationTracking";

const mockGetFgPerms = jest.fn();
const mockReqFgPerms = jest.fn();
const mockGetBgPerms = jest.fn();
const mockReqBgPerms = jest.fn();
const mockStartUpdates = jest.fn();
const mockStopUpdates = jest.fn();
const mockHasStarted = jest.fn();
const mockGetPosition = jest.fn();
const mockSecureStore: Record<string, string> = {};
let mockIsExpoGo = false;

jest.mock("expo", () => ({
  ...jest.requireActual("expo"),
  isRunningInExpoGo: () => mockIsExpoGo,
}));

jest.mock("expo-constants", () => ({
  expoConfig: { version: "0.1.0" },
}));

jest.mock("expo-crypto", () => ({
  randomUUID: jest.fn(() => "loc-uuid-1"),
}));

jest.mock("expo-secure-store", () => ({
  getItemAsync: jest.fn(async (key: string) => mockSecureStore[key] ?? null),
  setItemAsync: jest.fn(async (key: string, val: string) => {
    mockSecureStore[key] = val;
  }),
  deleteItemAsync: jest.fn(async (key: string) => {
    delete mockSecureStore[key];
  }),
}));

jest.mock("expo-task-manager", () => ({
  isTaskDefined: jest.fn(() => true),
  defineTask: jest.fn(),
}));

jest.mock("expo-location", () => ({
  Accuracy: { Balanced: 3 },
  getForegroundPermissionsAsync: (...args: unknown[]) => mockGetFgPerms(...args),
  requestForegroundPermissionsAsync: (...args: unknown[]) => mockReqFgPerms(...args),
  getBackgroundPermissionsAsync: (...args: unknown[]) => mockGetBgPerms(...args),
  requestBackgroundPermissionsAsync: (...args: unknown[]) => mockReqBgPerms(...args),
  startLocationUpdatesAsync: (...args: unknown[]) => mockStartUpdates(...args),
  stopLocationUpdatesAsync: (...args: unknown[]) => mockStopUpdates(...args),
  hasStartedLocationUpdatesAsync: (...args: unknown[]) => mockHasStarted(...args),
  getCurrentPositionAsync: (...args: unknown[]) => mockGetPosition(...args),
}));

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Android location tracking and temporary share management", () => {
  const originalOs = Platform.OS;

  beforeEach(() => {
    Platform.OS = "android";
    mockIsExpoGo = false;
    for (const key of Object.keys(mockSecureStore)) {
      delete mockSecureStore[key];
    }
    mockGetFgPerms.mockReset().mockResolvedValue({ status: "granted" });
    mockReqFgPerms.mockReset().mockResolvedValue({ status: "granted" });
    mockGetBgPerms.mockReset().mockResolvedValue({ status: "granted" });
    mockReqBgPerms.mockReset().mockResolvedValue({ status: "granted" });
    mockStartUpdates.mockReset().mockResolvedValue(undefined);
    mockStopUpdates.mockReset().mockResolvedValue(undefined);
    mockHasStarted.mockReset().mockResolvedValue(false);
    mockGetPosition.mockReset().mockResolvedValue({
      coords: { latitude: 12.9716, longitude: 77.5946, accuracy: 12 },
      timestamp: Date.now(),
    });
  });

  afterEach(() => {
    Platform.OS = originalOs;
    jest.restoreAllMocks();
  });

  it("handles two-stage permission refusal and foreground-only fallback accurately", async () => {
    mockGetFgPerms.mockResolvedValueOnce({ status: "undetermined" });
    mockReqFgPerms.mockResolvedValueOnce({ status: "denied" });

    const denied = await requestTwoStageLocationPermissions({ requestBackground: true });
    expect(denied.foregroundGranted).toBe(false);
    expect(denied.backgroundGranted).toBe(false);
    expect(mockReqBgPerms).not.toHaveBeenCalled();

    // Foreground granted, background denied -> foreground_only fallback without claiming bg tracking.
    mockGetFgPerms.mockResolvedValueOnce({ status: "granted" });
    mockGetBgPerms.mockResolvedValueOnce({ status: "undetermined" });
    mockReqBgPerms.mockResolvedValueOnce({ status: "denied" });

    const outcome = await startLocationTrackingSession({
      token: "jwt-loc-1",
      journeyId: "jrn-loc-1",
      requestBackground: true,
    });
    expect(outcome.mode).toBe("foreground_only");
    expect(mockStartUpdates).not.toHaveBeenCalled();

    // In Expo Go runtime, background service is skipped honestly with foreground fallback.
    mockIsExpoGo = true;
    const expoGoOutcome = await startLocationTrackingSession({
      token: "jwt-loc-1",
      journeyId: "jrn-loc-1",
      requestBackground: true,
    });
    expect(expoGoOutcome.mode).toBe("foreground_only");
    expect(expoGoOutcome.message).toMatch(/Expo Go/i);
    expect(mockStartUpdates).not.toHaveBeenCalled();
  });

  it("starts Android foreground-service tracking, uploads ANDROID source, and auto-stops on 409", async () => {
    const startOutcome = await startLocationTrackingSession({
      token: "jwt-loc-2",
      journeyId: "jrn-bg-2",
      requestBackground: true,
    });
    expect(startOutcome.mode).toBe("background");
    expect(mockStartUpdates).toHaveBeenCalledWith(
      NIGHTSHIELD_BACKGROUND_LOCATION_TASK,
      expect.objectContaining({
        foregroundService: expect.objectContaining({
          notificationTitle: "NightShield Location Sharing Active",
        }),
      }),
    );

    const fetchMock = jest
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        jsonResponse({
          accepted: true,
          received_at: "2026-12-17T21:05:00Z",
          expires_at_epoch: 1800000000,
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse(
          { error: { code: "CONFLICT", message: "Location consent revoked on Web." } },
          409,
        ),
      );

    await handleBackgroundLocationBatch({
      data: {
        locations: [
          {
            coords: {
              latitude: 12.9716,
              longitude: 77.5946,
              accuracy: 10,
              altitude: null,
              altitudeAccuracy: null,
              heading: null,
              speed: null,
            },
            timestamp: Date.now(),
          },
        ],
      },
      error: null,
    });

    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/v1/journeys/jrn-bg-2/location"),
      expect.objectContaining({
        method: "POST",
        body: expect.stringContaining('"source":"ANDROID"'),
      }),
    );

    // Clear rate-limit timestamp in stored metadata and trigger a 409 conflict auto-stop.
    mockSecureStore["nightshield.bg_location.meta"] = JSON.stringify({
      journeyId: "jrn-bg-2",
      lastUploadedAtMs: Date.now() - 30_000,
    });
    mockHasStarted.mockResolvedValue(true);

    await handleBackgroundLocationBatch({
      data: {
        locations: [
          {
            coords: {
              latitude: 12.98,
              longitude: 77.6,
              accuracy: 15,
              altitude: null,
              altitudeAccuracy: null,
              heading: null,
              speed: null,
            },
            timestamp: Date.now(),
          },
        ],
      },
      error: null,
    });

    expect(mockStopUpdates).toHaveBeenCalledWith(NIGHTSHIELD_BACKGROUND_LOCATION_TASK);
    expect(mockSecureStore["nightshield.bg_location.token"]).toBeUndefined();

    await stopBackgroundTracking();
  });

  it("displays location freshness, staleness warning, and revocation controls cleanly", async () => {
    const now = Date.now();
    expect(formatLocationFreshness(now - 5_000, now)).toEqual({
      label: "Just now",
      isStale: false,
    });
    expect(formatLocationFreshness(now - 240_000, now)).toEqual({
      label: "4m ago (stale)",
      isStale: true,
    });

    const onStop = jest.fn();
    const { unmount } = await render(
      <LocationSharingPanel
        consentEnabled
        isNonTerminal
        isUpdatingConsent={false}
        effectiveMode="background"
        statusMessage="Android foreground-service background tracking is active."
        lastReading={{
          latitude: 12.9716,
          longitude: 77.5946,
          accuracyMeters: 14,
          recordedAt: new Date(now - 240_000).toISOString(),
          uploadedAtMs: now - 240_000,
        }}
        freshness={{ label: "4m ago (stale)", isStale: true }}
        onToggleConsent={jest.fn()}
        onShareOnce={jest.fn()}
        onStartForeground={jest.fn()}
        onStartBackground={jest.fn()}
        onStopTracking={onStop}
      />,
    );

    expect(screen.getByText("Background Service Active")).toBeTruthy();
    expect(screen.getByText(/4m ago \(stale\)/)).toBeTruthy();
    expect(screen.getByText(/Reading is older than 3 minutes/i)).toBeTruthy();
    await fireEvent.press(screen.getByRole("button", { name: "Stop Sharing" }));
    expect(onStop).toHaveBeenCalledTimes(1);
    unmount();
  });

  it("creates, shares via Android sheet, and revokes temporary tracking share links", async () => {
    let shares = [
      {
        share_id: "shr-1",
        journey_id: "jrn-share-1",
        permissions: { include_location: false, include_destination: true },
        expires_at: new Date(Date.now() + 3600_000).toISOString(),
        revoked: false,
        created_at: "2026-12-17T20:00:00Z",
        last_accessed_at: null,
      },
    ];

    const shareSpy = jest
      .spyOn(Share, "share")
      .mockResolvedValue({ action: Share.sharedAction, activityType: undefined });

    jest.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url.endsWith("/shares") && method === "POST") {
        const created = {
          share_id: "shr-2",
          journey_id: "jrn-share-1",
          permissions: { include_location: false, include_destination: true },
          expires_at: new Date(Date.now() + 3600_000).toISOString(),
          revoked: false,
          created_at: "2026-12-17T21:00:00Z",
          last_accessed_at: null,
          token: "raw-share-token-abc123",
          share_path: "/share/raw-share-token-abc123",
        };
        shares = [created, ...shares];
        return Promise.resolve(jsonResponse(created));
      }
      if (url.endsWith("/shares/shr-1") && method === "DELETE") {
        shares = shares.map((s) => (s.share_id === "shr-1" ? { ...s, revoked: true } : s));
        return Promise.resolve(jsonResponse(shares.find((s) => s.share_id === "shr-1")));
      }
      return Promise.resolve(jsonResponse({ items: shares }));
    });

    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { unmount } = await render(
      <QueryClientProvider client={client}>
        <TemporarySharePanel
          token="jwt-share"
          journeyId="jrn-share-1"
          isActiveOrDraft
          consentEnabled={false}
        />
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText(/Active & Past Links \(1\)/i)).toBeTruthy();
    });

    expect(screen.getByLabelText("Include latest location pin")).toBeDisabled();

    await fireEvent.press(screen.getByRole("button", { name: "Create Expiring Share Link" }));
    await waitFor(() => {
      expect(screen.getByText("New Share Link Created (One-Time URL)")).toBeTruthy();
    });

    await fireEvent.press(screen.getByRole("button", { name: "Share Link via Android" }));
    expect(shareSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        url: expect.stringContaining("/share/raw-share-token-abc123"),
      }),
    );

    const revokeButtons = screen.getAllByRole("button", { name: "Revoke Link" });
    await fireEvent.press(revokeButtons[revokeButtons.length - 1]);
    await waitFor(() => {
      expect(screen.getByText(/REVOKED/)).toBeTruthy();
    });

    unmount();
    client.clear();
  });
});
