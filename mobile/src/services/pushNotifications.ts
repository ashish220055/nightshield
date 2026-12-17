import { isRunningInExpoGo } from "expo";
import Constants from "expo-constants";
import * as Notifications from "expo-notifications";
import { AndroidImportance } from "expo-notifications";
import { Platform } from "react-native";
import type { Journey } from "../types/api";
import { deregisterAndroidDevice, registerAndroidDevice } from "./deviceService";
import {
  deleteSecureItem,
  getOrCreateDeviceId,
  getSecureItem,
  setSecureItem,
} from "./secureStorage";

const REGISTERED_DEVICE_KEY = "nightshield.push.registered_id";
const REMINDER_PREFIX = "checkin-reminder-";

export interface PushRegistrationOutcome {
  status: "registered" | "denied" | "unavailable";
  deviceId?: string;
  message: string;
}

/**
 * Detect whether the app is executing inside Expo Go (where remote FCM APIs throw on SDK 53+ Android)
 * rather than an EAS Android development or production build.
 */
export function isExpoGoRuntime(): boolean {
  try {
    if (typeof isRunningInExpoGo === "function" && isRunningInExpoGo()) {
      return true;
    }
  } catch {
    // Fall back to Constants metadata if native ExpoGo module check is unavailable.
  }
  const meta = Constants as { executionEnvironment?: string; appOwnership?: string };
  return meta.executionEnvironment === "storeClient" || meta.appOwnership === "expo";
}

export function configureForegroundNotificationHandler(): void {
  try {
    Notifications.setNotificationHandler({
      handleNotification: async () => ({
        shouldShowBanner: true,
        shouldShowList: true,
        shouldPlaySound: true,
        shouldSetBadge: false,
      }),
    });
  } catch {
    // Avoid blocking app startup if notification handler setup fails in restricted runtimes.
  }
}

export async function ensureAndroidNotificationChannels(): Promise<void> {
  if (Platform.OS !== "android") return;
  try {
    await Notifications.setNotificationChannelAsync("nightshield-alerts", {
      name: "NightShield Alerts",
      importance: AndroidImportance.HIGH,
      vibrationPattern: [0, 250, 250, 250],
    });
    await Notifications.setNotificationChannelAsync("check-in-reminders", {
      name: "Check-In Reminders",
      importance: AndroidImportance.DEFAULT,
    });
  } catch {
    // Ignore channel setup errors so local/remote workflows do not crash.
  }
}

async function ensureNotificationPermission(): Promise<boolean> {
  await ensureAndroidNotificationChannels();
  const existingPerm = await Notifications.getPermissionsAsync();
  let finalStatus = existingPerm.status;
  if (finalStatus !== "granted") {
    const requested = await Notifications.requestPermissionsAsync();
    finalStatus = requested.status;
  }
  return finalStatus === "granted";
}

export async function requestAndRegisterPushDevice(
  authToken: string,
): Promise<PushRegistrationOutcome> {
  if (Platform.OS !== "android") {
    return {
      status: "unavailable",
      message: "Remote FCM device registration is active only on Android devices.",
    };
  }

  try {
    const granted = await ensureNotificationPermission();
    if (!granted) {
      return {
        status: "denied",
        message:
          "Notification permission denied. Check-in timers still run on the server, and contacts still receive escalations.",
      };
    }

    if (isExpoGoRuntime()) {
      return {
        status: "unavailable",
        message:
          "Running in Expo Go: remote FCM registration skipped (requires an EAS Android development build). Local check-in reminders remain active.",
      };
    }

    const deviceId = await getOrCreateDeviceId();
    const nativeToken = await Notifications.getDevicePushTokenAsync();
    const fcmToken = typeof nativeToken.data === "string" ? nativeToken.data.trim() : "";

    if (!fcmToken || fcmToken.length < 16) {
      return {
        status: "unavailable",
        message:
          "FCM push token unavailable in this runtime (requires an EAS Android build with google-services.json). Local reminders remain available.",
      };
    }

    const appVersion = Constants.expoConfig?.version ?? "0.1.0";
    await registerAndroidDevice(authToken, {
      device_id: deviceId,
      platform: "ANDROID",
      fcm_token: fcmToken,
      app_version: appVersion,
    });
    await setSecureItem(REGISTERED_DEVICE_KEY, deviceId);

    return {
      status: "registered",
      deviceId,
      message: "Android device registered for remote FCM safety alerts.",
    };
  } catch (err) {
    return {
      status: "unavailable",
      message:
        err instanceof Error
          ? `Push registration unavailable: ${err.message}`
          : "Push registration unavailable; local reminder fallback remains active.",
    };
  }
}

export function subscribePushTokenRefresh(authToken: string): () => void {
  // Remote push-token listeners throw in Expo Go on Android (SDK 53+); only enable in EAS/dev builds.
  if (Platform.OS !== "android" || isExpoGoRuntime()) {
    return () => undefined;
  }

  try {
    const subscription = Notifications.addPushTokenListener((nextToken) => {
      const raw = typeof nextToken.data === "string" ? nextToken.data.trim() : "";
      if (!raw || raw.length < 16) return;

      void (async () => {
        try {
          const deviceId = await getOrCreateDeviceId();
          await registerAndroidDevice(authToken, {
            device_id: deviceId,
            platform: "ANDROID",
            fcm_token: raw,
            app_version: Constants.expoConfig?.version ?? "0.1.0",
          });
        } catch {
          // Silent retry occurs on next foreground resume or app startup.
        }
      })();
    });

    return () => subscription.remove();
  } catch {
    return () => undefined;
  }
}

export async function deregisterPushOnSignOut(authToken: string): Promise<void> {
  try {
    const registeredId = await getSecureItem(REGISTERED_DEVICE_KEY);
    if (registeredId) {
      await deregisterAndroidDevice(authToken, registeredId);
    }
  } catch {
    // Best-effort cleanup on sign-out; expired/invalid tokens are auto-disabled server-side.
  } finally {
    await deleteSecureItem(REGISTERED_DEVICE_KEY);
    await cancelAllLocalReminders();
  }
}

export async function cancelAllLocalReminders(): Promise<void> {
  try {
    const scheduled = await Notifications.getAllScheduledNotificationsAsync();
    await Promise.all(
      scheduled
        .filter((item) => item.identifier.startsWith(REMINDER_PREFIX))
        .map((item) => Notifications.cancelScheduledNotificationAsync(item.identifier)),
    );
  } catch {
    // Ignore local notification cleanup errors in unsupported runtimes.
  }
}

/**
 * Schedule at most one deterministic local fallback reminder for the current PENDING check-in.
 * Cancels stale reminders automatically whenever the journey advances on Web or Android.
 */
export async function syncLocalCheckInReminder(journey: Journey | null | undefined): Promise<void> {
  try {
    const currentCheckIn = journey?.current_checkin;
    const shouldSchedule =
      Boolean(journey) &&
      journey?.status === "ACTIVE" &&
      currentCheckIn?.status === "PENDING" &&
      Date.parse(currentCheckIn.reminder_at) > Date.now() + 5_000;

    const targetIdentifier =
      shouldSchedule && currentCheckIn ? `${REMINDER_PREFIX}${currentCheckIn.checkin_id}` : null;

    const scheduled = await Notifications.getAllScheduledNotificationsAsync();
    let alreadyScheduled = false;
    for (const item of scheduled) {
      if (!item.identifier.startsWith(REMINDER_PREFIX)) continue;
      if (targetIdentifier && item.identifier === targetIdentifier) {
        alreadyScheduled = true;
      } else {
        await Notifications.cancelScheduledNotificationAsync(item.identifier);
      }
    }

    if (!shouldSchedule || !journey || !currentCheckIn || alreadyScheduled) {
      return;
    }

    const perm = await Notifications.getPermissionsAsync();
    if (perm.status !== "granted") {
      return;
    }

    await Notifications.scheduleNotificationAsync({
      identifier: targetIdentifier!,
      content: {
        title: "NightShield Check-In Reminder",
        body: `Your check-in #${currentCheckIn.sequence} for ${journey.destination_label} is due soon.`,
        data: {
          type: "LOCAL_CHECKIN_REMINDER",
          journey_id: journey.journey_id,
          checkin_id: currentCheckIn.checkin_id,
        },
      },
      trigger: {
        type: Notifications.SchedulableTriggerInputTypes.DATE,
        date: new Date(currentCheckIn.reminder_at),
        ...(Platform.OS === "android" ? { channelId: "check-in-reminders" } : {}),
      },
    });
  } catch {
    // Fallback reminders are best-effort; backend remains source of truth.
  }
}

