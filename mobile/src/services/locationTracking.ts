import * as Location from "expo-location";
import * as TaskManager from "expo-task-manager";
import { Platform } from "react-native";
import { ApiError } from "./apiClient";
import { submitJourneyLocation } from "./journeyService";
import { isExpoGoRuntime } from "./pushNotifications";
import { deleteSecureItem, getSecureItem, setSecureItem } from "./secureStorage";

export const NIGHTSHIELD_BACKGROUND_LOCATION_TASK = "nightshield-background-location";

const BG_META_KEY = "nightshield.bg_location.meta";
const BG_TOKEN_KEY = "nightshield.bg_location.token";
const MIN_BG_UPLOAD_INTERVAL_MS = 15_000;

export interface BackgroundTrackingMeta {
  journeyId: string;
  lastUploadedAtMs?: number;
  lastReading?: {
    latitude: number;
    longitude: number;
    accuracyMeters: number;
    recordedAt: string;
    uploadedAtMs: number;
  };
  lastError?: string;
}

export interface TwoStagePermissionResult {
  foregroundGranted: boolean;
  backgroundGranted: boolean;
  reason?: string;
}

export type TrackingStartMode = "background" | "foreground_only" | "denied" | "unavailable";

export interface TrackingStartOutcome {
  mode: TrackingStartMode;
  message: string;
}

async function readTrackingMeta(): Promise<BackgroundTrackingMeta | null> {
  const raw = await getSecureItem(BG_META_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as BackgroundTrackingMeta;
  } catch {
    return null;
  }
}

async function writeTrackingMeta(meta: BackgroundTrackingMeta): Promise<void> {
  await setSecureItem(BG_META_KEY, JSON.stringify(meta));
}

export async function getStoredLastReading(): Promise<BackgroundTrackingMeta["lastReading"] | null> {
  const meta = await readTrackingMeta();
  return meta?.lastReading ?? null;
}

export async function getStoredTrackingError(): Promise<string | null> {
  const meta = await readTrackingMeta();
  return meta?.lastError ?? null;
}

/**
 * Stop Android foreground-service location updates and erase stored background tracking state.
 */
export async function stopBackgroundTracking(): Promise<void> {
  try {
    if (
      Platform.OS !== "web" &&
      !isExpoGoRuntime() &&
      typeof Location.hasStartedLocationUpdatesAsync === "function"
    ) {
      const started = await Location.hasStartedLocationUpdatesAsync(
        NIGHTSHIELD_BACKGROUND_LOCATION_TASK,
      );
      if (started) {
        await Location.stopLocationUpdatesAsync(NIGHTSHIELD_BACKGROUND_LOCATION_TASK);
      }
    }
  } catch {
    // Best-effort task cleanup; clear persisted credentials regardless.
  } finally {
    await deleteSecureItem(BG_META_KEY);
    await deleteSecureItem(BG_TOKEN_KEY);
  }
}

export async function isBackgroundTrackingRunning(): Promise<boolean> {
  if (Platform.OS === "web" || isExpoGoRuntime()) {
    return false;
  }
  try {
    const started = await Location.hasStartedLocationUpdatesAsync(
      NIGHTSHIELD_BACKGROUND_LOCATION_TASK,
    );
    if (!started) return false;
    const meta = await readTrackingMeta();
    return Boolean(meta?.journeyId);
  } catch {
    return false;
  }
}

/**
 * Process batched locations delivered by expo-task-manager (exported for deterministic tests).
 */
export async function handleBackgroundLocationBatch(body: {
  data?: { locations?: Location.LocationObject[] };
  error?: { message?: string } | null;
}): Promise<void> {
  const meta = await readTrackingMeta();
  const token = await getSecureItem(BG_TOKEN_KEY);
  if (!meta?.journeyId || !token) {
    await stopBackgroundTracking();
    return;
  }

  if (body.error) {
    await writeTrackingMeta({
      ...meta,
      lastError: body.error.message ?? "OS background location update failed.",
    });
    return;
  }

  const locations = body.data?.locations ?? [];
  if (locations.length === 0) return;

  const latest = locations[locations.length - 1];
  const nowMs = Date.now();
  if (meta.lastUploadedAtMs && nowMs - meta.lastUploadedAtMs < MIN_BG_UPLOAD_INTERVAL_MS) {
    return;
  }

  const recordedAt = new Date(latest.timestamp || nowMs).toISOString();
  const accuracyMeters =
    typeof latest.coords.accuracy === "number" && Number.isFinite(latest.coords.accuracy)
      ? Math.max(0, latest.coords.accuracy)
      : 50;

  try {
    await submitJourneyLocation(token, meta.journeyId, {
      latitude: latest.coords.latitude,
      longitude: latest.coords.longitude,
      accuracy_meters: accuracyMeters,
      recorded_at: recordedAt,
      source: "ANDROID",
    });

    await writeTrackingMeta({
      journeyId: meta.journeyId,
      lastUploadedAtMs: nowMs,
      lastReading: {
        latitude: latest.coords.latitude,
        longitude: latest.coords.longitude,
        accuracyMeters,
        recordedAt,
        uploadedAtMs: nowMs,
      },
      lastError: undefined,
    });
  } catch (err) {
    if (err instanceof ApiError && (err.status === 401 || err.status === 403 || err.status === 409)) {
      // Stop immediately when consent is revoked, session expires, or journey becomes terminal.
      await stopBackgroundTracking();
      return;
    }
    await writeTrackingMeta({
      ...meta,
      lastError:
        err instanceof Error
          ? err.message
          : "Network interruption prevented location upload; retrying on next update.",
    });
  }
}

try {
  if (
    typeof TaskManager.isTaskDefined === "function" &&
    !TaskManager.isTaskDefined(NIGHTSHIELD_BACKGROUND_LOCATION_TASK)
  ) {
    TaskManager.defineTask(NIGHTSHIELD_BACKGROUND_LOCATION_TASK, async (body) => {
      await handleBackgroundLocationBatch(
        body as {
          data?: { locations?: Location.LocationObject[] };
          error?: { message?: string } | null;
        },
      );
    });
  }
} catch {
  // Safe guard in unsupported web/Jest runtimes when TaskManager stub omits defineTask.
}

/**
 * Request Foreground ("While using the app") first, then Background ("Allow all the time")
 * only if Stage 1 succeeded and background mode was explicitly requested.
 */
export async function requestTwoStageLocationPermissions(options: {
  requestBackground: boolean;
}): Promise<TwoStagePermissionResult> {
  try {
    const fgExisting = await Location.getForegroundPermissionsAsync();
    let fgStatus = fgExisting.status;
    if (fgStatus !== "granted") {
      const fgReq = await Location.requestForegroundPermissionsAsync();
      fgStatus = fgReq.status;
    }

    if (fgStatus !== "granted") {
      return {
        foregroundGranted: false,
        backgroundGranted: false,
        reason:
          "Location permission was denied. Check-in monitoring still continues normally on the server.",
      };
    }

    if (!options.requestBackground || Platform.OS === "web") {
      return { foregroundGranted: true, backgroundGranted: false };
    }

    const bgExisting = await Location.getBackgroundPermissionsAsync();
    let bgStatus = bgExisting.status;
    if (bgStatus !== "granted") {
      const bgReq = await Location.requestBackgroundPermissionsAsync();
      bgStatus = bgReq.status;
    }

    return {
      foregroundGranted: true,
      backgroundGranted: bgStatus === "granted",
      reason:
        bgStatus === "granted"
          ? undefined
          : "Background location was not granted; falling back to foreground-only updates while NightShield is open.",
    };
  } catch (err) {
    return {
      foregroundGranted: false,
      backgroundGranted: false,
      reason:
        err instanceof Error
          ? err.message
          : "Unable to verify Android location permissions.",
    };
  }
}

export async function startLocationTrackingSession(params: {
  token: string;
  journeyId: string;
  requestBackground: boolean;
}): Promise<TrackingStartOutcome> {
  const perms = await requestTwoStageLocationPermissions({
    requestBackground: params.requestBackground,
  });

  if (!perms.foregroundGranted) {
    await stopBackgroundTracking();
    return {
      mode: "denied",
      message: perms.reason ?? "Location permission denied.",
    };
  }

  // Only start OS foreground-service background updates in EAS/native builds with Always permission.
  if (params.requestBackground && perms.backgroundGranted && Platform.OS === "android") {
    if (isExpoGoRuntime()) {
      return {
        mode: "foreground_only",
        message:
          "Running in Expo Go: sharing continues in foreground while NightShield stays open (Android background foreground-service requires an EAS build).",
      };
    }

    try {
      await setSecureItem(BG_TOKEN_KEY, params.token);
      await writeTrackingMeta({ journeyId: params.journeyId });
      await Location.startLocationUpdatesAsync(NIGHTSHIELD_BACKGROUND_LOCATION_TASK, {
        accuracy: Location.Accuracy.Balanced,
        timeInterval: 20_000,
        distanceInterval: 25,
        deferredUpdatesInterval: 20_000,
        pausesUpdatesAutomatically: false,
        foregroundService: {
          notificationTitle: "NightShield Location Sharing Active",
          notificationBody:
            "Optional location updates are active for your monitored journey. Tap NightShield to stop anytime.",
          notificationColor: "#38bdf8",
          killServiceOnDestroy: true,
        },
      });
      return {
        mode: "background",
        message: "Android foreground-service background tracking is active.",
      };
    } catch (err) {
      await stopBackgroundTracking();
      return {
        mode: "foreground_only",
        message:
          err instanceof Error
            ? `Background service could not start (${err.message}); sharing in foreground only while app is open.`
            : "Background service unavailable; falling back to foreground sharing while app is open.",
      };
    }
  }

  await stopBackgroundTracking();
  return {
    mode: "foreground_only",
    message:
      perms.reason ??
      "Foreground location sharing active while NightShield stays open on screen.",
  };
}

export async function captureSingleLocationSample(): Promise<{
  latitude: number;
  longitude: number;
  accuracyMeters: number;
  recordedAt: string;
}> {
  const position = await Location.getCurrentPositionAsync({
    accuracy: Location.Accuracy.Balanced,
  });
  const accuracyMeters =
    typeof position.coords.accuracy === "number" && Number.isFinite(position.coords.accuracy)
      ? Math.max(0, position.coords.accuracy)
      : 50;
  return {
    latitude: position.coords.latitude,
    longitude: position.coords.longitude,
    accuracyMeters,
    recordedAt: new Date(position.timestamp || Date.now()).toISOString(),
  };
}
