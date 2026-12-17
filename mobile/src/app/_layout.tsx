import "react-native-get-random-values";
import "../services/locationTracking";
import { useEffect } from "react";
import { AppState, type AppStateStatus, Platform } from "react-native";
import NetInfo from "@react-native-community/netinfo";
import { focusManager, onlineManager, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import * as Notifications from "expo-notifications";
import { router, Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { AuthProvider, useAuth } from "../context/AuthContext";
import {
  configureForegroundNotificationHandler,
  requestAndRegisterPushDevice,
  subscribePushTokenRefresh,
} from "../services/pushNotifications";
import { colors } from "../theme/tokens";

configureForegroundNotificationHandler();

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 10_000,
    },
  },
});

function onAppStateChange(status: AppStateStatus): void {
  if (Platform.OS !== "web") {
    focusManager.setFocused(status === "active");
  }
}

export function PushLifecycleBridge() {
  const { session } = useAuth();
  const token = session?.idToken ?? "";

  useEffect(() => {
    if (!token) return;
    let active = true;
    let unsubscribeRefresh: () => void = () => undefined;
    let tapSub: { remove: () => void } | null = null;

    void (async () => {
      try {
        await requestAndRegisterPushDevice(token);
        if (!active) return;
        unsubscribeRefresh = subscribePushTokenRefresh(token);
      } catch {
        // Never allow push setup issues (e.g. Expo Go runtime limits) to crash app launch.
      }
    })();

    try {
      tapSub = Notifications.addNotificationResponseReceivedListener(() => {
        void queryClient.invalidateQueries({ queryKey: ["journeys"] });
        router.replace("/(tabs)");
      });
    } catch {
      tapSub = null;
    }

    return () => {
      active = false;
      unsubscribeRefresh();
      tapSub?.remove();
    };
  }, [token]);

  return null;
}

export default function RootLayout() {
  useEffect(() => {
    onlineManager.setEventListener((setOnline) => {
      return NetInfo.addEventListener((state) => {
        setOnline(Boolean(state.isConnected));
      });
    });

    const subscription = AppState.addEventListener("change", onAppStateChange);
    return () => {
      subscription.remove();
    };
  }, []);

  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <PushLifecycleBridge />
        <StatusBar style="light" />
        <Stack
          screenOptions={{
            headerStyle: { backgroundColor: colors.bgPrimary },
            headerTintColor: colors.textPrimary,
            contentStyle: { backgroundColor: colors.bgPrimary },
          }}
        >
          <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
          <Stack.Screen name="(auth)" options={{ headerShown: false }} />
          <Stack.Screen name="journey/[id]" options={{ title: "Journey Details" }} />
        </Stack>
      </AuthProvider>
    </QueryClientProvider>
  );
}
