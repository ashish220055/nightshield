import NetInfo from "@react-native-community/netinfo";
import React from "react";
import { act, render, screen, waitFor } from "@testing-library/react-native";
import { OfflineBanner } from "../src/components/OfflineBanner";

type NetListener = (state: { isConnected: boolean | null }) => void;

describe("OfflineBanner mobile connectivity guard", () => {
  afterEach(() => {
    jest.restoreAllMocks();
  });

  it("renders offline warning when NetInfo reports disconnected and hides when connected", async () => {
    const listeners: NetListener[] = [];
    jest.spyOn(NetInfo, "fetch").mockResolvedValue({ isConnected: false } as never);
    jest.spyOn(NetInfo, "addEventListener").mockImplementation((cb) => {
      listeners.push(cb as NetListener);
      return jest.fn();
    });

    const { unmount } = await render(<OfflineBanner />);

    await waitFor(() => {
      expect(screen.getByText(/Offline — Network Disconnected/i)).toBeTruthy();
    });

    await act(async () => {
      listeners[0]?.({ isConnected: true });
    });
    await waitFor(() => {
      expect(screen.queryByText(/Offline — Network Disconnected/i)).toBeNull();
    });

    unmount();
  });
});
