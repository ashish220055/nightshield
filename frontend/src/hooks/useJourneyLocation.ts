import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../services/apiClient";
import { submitJourneyLocation } from "../services/journeyService";

export type GeolocationUiStatus =
  | "idle"
  | "requesting"
  | "shared"
  | "denied"
  | "unavailable"
  | "timeout"
  | "error";

export interface LastLocationReading {
  latitude: number;
  longitude: number;
  accuracyMeters: number;
  recordedAt: string;
  uploadedAtMs: number;
}

interface UseJourneyLocationOptions {
  token: string;
  journeyId: string;
  consentEnabled: boolean;
  isActive: boolean;
  onUploaded?: () => void;
}

const STALE_THRESHOLD_MS = 180_000;
const AUTO_POLL_INTERVAL_MS = 20_000;

export function useJourneyLocation({
  token,
  journeyId,
  consentEnabled,
  isActive,
  onUploaded,
}: UseJourneyLocationOptions) {
  const [status, setStatus] = useState<GeolocationUiStatus>("idle");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [lastReading, setLastReading] = useState<LastLocationReading | null>(null);
  const [autoSharing, setAutoSharing] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());
  const intervalRef = useRef<number | null>(null);

  const canShare = Boolean(token && journeyId && consentEnabled && isActive);

  useEffect(() => {
    if (!canShare && autoSharing) {
      setAutoSharing(false);
    }
  }, [canShare, autoSharing]);

  useEffect(() => {
    if (!lastReading) return;
    const timer = window.setInterval(() => setNowMs(Date.now()), 15_000);
    return () => window.clearInterval(timer);
  }, [lastReading]);

  const shareCurrentLocation = useCallback(async () => {
    if (!canShare) {
      setErrorMessage("Enable location sharing consent on an active journey first.");
      setStatus("error");
      return;
    }

    if (typeof navigator === "undefined" || !navigator.geolocation) {
      setStatus("unavailable");
      setErrorMessage(
        "Browser geolocation is not available on this device. Check-ins still continue normally.",
      );
      setAutoSharing(false);
      return;
    }

    setStatus("requesting");
    setErrorMessage(null);

    await new Promise<void>((resolve) => {
      navigator.geolocation.getCurrentPosition(
        async (position) => {
          try {
            const recordedAt = new Date(position.timestamp || Date.now()).toISOString();
            await submitJourneyLocation(token, journeyId, {
              latitude: position.coords.latitude,
              longitude: position.coords.longitude,
              accuracy_meters: Number.isFinite(position.coords.accuracy)
                ? position.coords.accuracy
                : 50,
              recorded_at: recordedAt,
            });
            const uploadedAtMs = Date.now();
            setNowMs(uploadedAtMs);
            setLastReading({
              latitude: position.coords.latitude,
              longitude: position.coords.longitude,
              accuracyMeters: position.coords.accuracy,
              recordedAt,
              uploadedAtMs,
            });
            setStatus("shared");
            onUploaded?.();
          } catch (err) {
            setStatus("error");
            setErrorMessage(
              err instanceof ApiError
                ? err.message
                : "Could not upload location update to NightShield.",
            );
          } finally {
            resolve();
          }
        },
        (geoError) => {
          if (geoError.code === 1) {
            setStatus("denied");
            setErrorMessage(
              "Location permission was denied. Your check-ins still work; allow location access in browser settings if you want to share coordinates.",
            );
            setAutoSharing(false);
          } else if (geoError.code === 3) {
            setStatus("timeout");
            setErrorMessage("Location request timed out. Try again when signal improves.");
          } else {
            setStatus("unavailable");
            setErrorMessage(
              "Location signal is currently unavailable. Journey monitoring continues normally.",
            );
          }
          resolve();
        },
        {
          enableHighAccuracy: true,
          timeout: 10_000,
          maximumAge: 15_000,
        },
      );
    });
  }, [canShare, journeyId, onUploaded, token]);

  useEffect(() => {
    if (intervalRef.current !== null) {
      window.clearInterval(intervalRef.current);
      intervalRef.current = null;
    }
    if (!autoSharing || !canShare) {
      return;
    }
    void shareCurrentLocation();
    intervalRef.current = window.setInterval(() => {
      void shareCurrentLocation();
    }, AUTO_POLL_INTERVAL_MS);

    return () => {
      if (intervalRef.current !== null) {
        window.clearInterval(intervalRef.current);
        intervalRef.current = null;
      }
    };
  }, [autoSharing, canShare, shareCurrentLocation]);

  const isStale = lastReading ? nowMs - lastReading.uploadedAtMs > STALE_THRESHOLD_MS : false;

  return {
    status,
    errorMessage,
    lastReading,
    isStale,
    autoSharing,
    canShare,
    shareCurrentLocation,
    toggleAutoSharing: () => setAutoSharing((prev) => !prev),
  };
}
