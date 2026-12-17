import { apiFetch } from "./apiClient";
import type {
  DeleteDeviceResponse,
  DeviceRegistrationResponse,
  RegisterDeviceRequest,
} from "../types/api";

export function registerAndroidDevice(
  token: string,
  payload: RegisterDeviceRequest,
): Promise<DeviceRegistrationResponse> {
  return apiFetch<DeviceRegistrationResponse>("/api/v1/me/devices", {
    method: "POST",
    token,
    body: JSON.stringify(payload),
  });
}

export function deregisterAndroidDevice(
  token: string,
  deviceId: string,
): Promise<DeleteDeviceResponse> {
  return apiFetch<DeleteDeviceResponse>(
    `/api/v1/me/devices/${encodeURIComponent(deviceId)}`,
    {
      method: "DELETE",
      token,
    },
  );
}
