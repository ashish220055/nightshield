import type { StorageAdapter } from "amazon-cognito-identity-js";
import * as Crypto from "expo-crypto";
import * as SecureStore from "expo-secure-store";

const DEVICE_ID_KEY = "nightshield.device.id";
const COGNITO_PREFIX = "nightshield.cog.v1.";

function toStoreKey(rawKey: string): string {
  // SecureStore keys on Android/iOS permit [A-Za-z0-9._-] up to reasonable length.
  const sanitized = rawKey.replace(/[^A-Za-z0-9._-]/g, "_");
  return `${COGNITO_PREFIX}${sanitized}`.slice(0, 200);
}

export async function getSecureItem(key: string): Promise<string | null> {
  try {
    return await SecureStore.getItemAsync(key);
  } catch {
    return null;
  }
}

export async function setSecureItem(key: string, value: string): Promise<void> {
  try {
    await SecureStore.setItemAsync(key, value);
  } catch {
    // Ignore storage quota or keystore unavailability errors gracefully.
  }
}

export async function deleteSecureItem(key: string): Promise<void> {
  try {
    await SecureStore.deleteItemAsync(key);
  } catch {
    // Ignore cleanup errors.
  }
}

export async function getOrCreateDeviceId(): Promise<string> {
  const existing = await getSecureItem(DEVICE_ID_KEY);
  if (existing && existing.trim()) {
    return existing;
  }
  const generated = Crypto.randomUUID();
  await setSecureItem(DEVICE_ID_KEY, generated);
  return generated;
}

/**
 * Async StorageAdapter for amazon-cognito-identity-js v10 backed by
 * Android Keystore-encrypted expo-secure-store.
 */
export class SecureStoreCognitoStorage implements StorageAdapter {
  async getItem(key: string): Promise<string | null> {
    return getSecureItem(toStoreKey(key));
  }

  async setItem(key: string, value: string): Promise<void> {
    await setSecureItem(toStoreKey(key), value);
  }

  async removeItem(key: string): Promise<void> {
    await deleteSecureItem(toStoreKey(key));
  }
}
