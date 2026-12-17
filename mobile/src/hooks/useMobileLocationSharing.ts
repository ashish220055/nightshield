import * as Location from "expo-location";
import { useCallback, useEffect, useRef, useState } from "react";
import { AppState, type AppStateStatus } from "react-native";
import { ApiError } from "../services/apiClient";
import { submitJourneyLocation } from "../services/journeyService";
import {
  captureSingleLocationSample,
  getStoredLastReading,
  getStoredTrackingError,
  isBackgroundTrackingRunning,
  requestTwoStageLocationPermissions,
  startLocationTrackingSession,
  stopBackgroundTracking,
} from "../services/locationTracking";

export type TrackingUiMode =
  | "off"
  | "idle"
  | "requesting"
  | "foreground"
  | "background"
  | "denied"
  | "error";

export interface LastLocationReading {
  latitude: number;
  longitude: number;
  accuracyMeters: number;
  recordedAt: string;
  uploadedAtMs: number;
}

interface UseMobileLocationSharingOptions {
  token: string;
  journeyId: string;
  consentEnabled: boolean;
  isActive: boolean;
  shareExpiresAt: string | null;
  onUploaded?: () => void;
  onJourneyOutOfSync?: () => void;
}

const STALE_THRESHOLD_MS = 180_000;
const FOREGROUND_POLL_MS = 20_000;

export function formatLocationFreshness(uploadedAtMs: number, nowMs: number): {
  label: string;
  isStale: boolean;
} {
  const ageSec = Math.max(0, Math.floor((nowMs - uploadedAtMs) / 1000));
  const isStale = nowMs - uploadedAtMs > STALE_THRESHOLD_MS;
  if (ageSec < 10) {
    return { label: "Just now", isStale: false };
  }
  if (ageSec < 60) {
    return { label: `${ageSec}s ago`, isStale };
  }
  const mins = Math.floor(ageSec / 60);
  return {
    label: isStale ? `${mins}m ago (stale)` : `${mins}m ago`,
    isStale,
  };
}

export function useMobileLocationSharing({
  token,
  journeyId,
  consentEnabled,
  isActive,
  shareExpiresAt,
  onUploaded,
  onJourneyOutOfSync,
}: UseMobileLocationSharingOptions) {
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [uiMode, setUiMode] = useState<TrackingUiMode>("idle");
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [lastReading, setLastReading] = useState<LastLocationReading | null>(null);
  const fgIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const shareExpired =
    Boolean(shareExpiresAt) && Date.parse(shareExpiresAt ?? "") <= nowMs;
  const canShare = Boolean(token && journeyId && consentEnabled && isActive && !shareExpired);

  const clearFgInterval = useCallback(() => {
    if (fgIntervalRef.current !== null) {
      clearInterval(fgIntervalRef.current);
      fgIntervalRef.current = null;
    }
  }, []);

  const syncRuntimeState = useCallback(async () => {
    const runningBg = await isBackgroundTrackingRunning();
    const storedReading = await getStoredLastReading();
    const storedErr = await getStoredTrackingError();
    if (storedReading) {
      setLastReading((prev) =>
        !prev || storedReading.uploadedAtMs > prev.uploadedAtMs ? storedReading : prev,
      );
    }
    if (storedErr) {
      setStatusMessage(storedErr);
    }
    if (!canShare) {
      clearFgInterval();
      if (runningBg) {
        await stopBackgroundTracking();
      }
      setUiMode("off");
      return;
    }

    const fgPerm = await Location.getForegroundPermissionsAsync().catch(() => null);
    if (fgPerm && fgPerm.status === "denied") {
      clearFgInterval();
      if (runningBg) {
        await stopBackgroundTracking();
      }
      setUiMode("denied");
      setStatusMessage(
        "Location permission was denied or revoked in Android Settings. Check-ins still continue normally.",
      );
      return;
    }

    if (runningBg) {
      setUiMode("background");
    }
  }, [canShare, clearFgInterval]);

  // Stop sharing automatically when consent is disabled, journey ends, or share expires.
  useEffect(() => {
    let active = true;
    void (async () => {
      if (!canShare) {
        clearFgInterval();
        await stopBackgroundTracking();
      }
      if (active) {
        await syncRuntimeState();
      }
    })();
    return () => {
      active = false;
    };
  }, [canShare, clearFgInterval, syncRuntimeState]);

  // Re-verify background service & OS permission status when returning to foreground.
  useEffect(() => {
    const sub = AppState.addEventListener("change", (nextState: AppStateStatus) => {
      if (nextState === "active") {
        setNowMs(Date.now());
        void syncRuntimeState();
      }
    });
    return () => sub.remove();
  }, [syncRuntimeState]);

  // Update freshness ticker & cleanup timers on unmount.
  useEffect(() => {
    const timer = setInterval(() => setNowMs(Date.now()), 15_000);
    return () => {
      clearInterval(timer);
      clearFgInterval();
    };
  }, [clearFgInterval]);

  const uploadSingleSample = useCallback(async (): Promise<boolean> => {
    if (!canShare) {
      setUiMode("off");
      setStatusMessage("Enable location consent on an active journey first.");
      return false;
    }

    try {
      const sample = await captureSingleLocationSample();
      await submitJourneyLocation(token, journeyId, {
        latitude: sample.latitude,
        longitude: sample.longitude,
        accuracy_meters: sample.accuracyMeters,
        recorded_at: sample.recordedAt,
        source: "ANDROID",
      });
      const uploadedAtMs = Date.now();
      setNowMs(uploadedAtMs);
      setLastReading({ ...sample, uploadedAtMs });
      setStatusMessage(null);
      onUploaded?.();
      return true;
    } catch (err) {
      if (err instanceof ApiError && (err.status === 401 || err.status === 403 || err.status === 409)) {
        clearFgInterval();
        await stopBackgroundTracking();
        setUiMode("off");
        setStatusMessage(err.message);
        onJourneyOutOfSync?.();
        return false;
      }
      setUiMode("error");
      setStatusMessage(
        err instanceof Error ? err.message : "Could not upload location update.",
      );
      return false;
    }
  }, [canShare, clearFgInterval, journeyId, onJourneyOutOfSync, onUploaded, token]);

  const shareOnce = useCallback(async () => {
    if (!canShare) {
      setStatusMessage("Enable location consent on an active journey first.");
      return;
    }
    setUiMode("requesting");
    setStatusMessage(null);
    const perms = await requestTwoStageLocationPermissions({ requestBackground: false });
    if (!perms.foregroundGranted) {
      setUiMode("denied");
      setStatusMessage(perms.reason ?? "Location permission denied.");
      return;
    }
    const ok = await uploadSingleSample();
    if (ok) {
      setUiMode((prev) => (prev === "background" ? "background" : "idle"));
    }
  }, [canShare, uploadSingleSample]);

  const startContinuous = useCallback(
    async (options: { background: boolean }) => {
      if (!canShare) {
        setStatusMessage("Enable location consent on an active journey first.");
        return;
      }
      setUiMode("requesting");
      clearFgInterval();

      const outcome = await startLocationTrackingSession({
        token,
        journeyId,
        requestBackground: options.background,
      });
      setStatusMessage(outcome.message);

      if (outcome.mode === "denied" || outcome.mode === "unavailable") {
        setUiMode("denied");
        return;
      }

      if (outcome.mode === "background") {
        setUiMode("background");
        await uploadSingleSample();
        return;
      }

      // Foreground-only active tracking while app stays open.
      setUiMode("foreground");
      await uploadSingleSample();
      fgIntervalRef.current = setInterval(() => {
        void uploadSingleSample();
      }, FOREGROUND_POLL_MS);
    },
    [canShare, clearFgInterval, journeyId, token, uploadSingleSample],
  );

  const stopContinuous = useCallback(async () => {
    clearFgInterval();
    await stopBackgroundTracking();
    setUiMode(canShare ? "idle" : "off");
    setStatusMessage("Live location updates stopped.");
  }, [canShare, clearFgInterval]);

  const freshness = lastReading
    ? formatLocationFreshness(lastReading.uploadedAtMs, nowMs)
    : null;

  return {
    canShare,
    shareExpired,
    effectiveMode: canShare ? uiMode : "off",
    statusMessage,
    lastReading,
    freshness,
    shareOnce,
    startContinuous,
    stopContinuous,
  };
}
