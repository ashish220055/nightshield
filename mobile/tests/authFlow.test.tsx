import React from "react";
import { Text } from "react-native";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react-native";
import SignInScreen from "../src/app/(auth)/sign-in";
import { AuthProvider, useAuth } from "../src/context/AuthContext";
import { apiFetch } from "../src/services/apiClient";
import {
  CognitoAuthAdapter,
  MockAuthAdapter,
  type AuthAdapter,
} from "../src/services/authService";
import { getOrCreateDeviceId, SecureStoreCognitoStorage } from "../src/services/secureStorage";

const mockSecureBackingStore = new Map<string, string>();
const mockReplace = jest.fn();
const mockReact = React;
const mockText = Text;

jest.mock("expo-secure-store", () => ({
  getItemAsync: jest.fn(async (key: string) => mockSecureBackingStore.get(key) ?? null),
  setItemAsync: jest.fn(async (key: string, value: string) => {
    mockSecureBackingStore.set(key, value);
  }),
  deleteItemAsync: jest.fn(async (key: string) => {
    mockSecureBackingStore.delete(key);
  }),
}));

jest.mock("expo-crypto", () => ({
  randomUUID: jest.fn(() => "dev-uuid-1234"),
}));

jest.mock("expo-router", () => ({
  Link: ({ children }: { children: React.ReactNode }) =>
    mockReact.createElement(mockText, null, children),
  Redirect: ({ href }: { href: string }) =>
    mockReact.createElement(mockText, null, `REDIRECT:${href}`),
  router: { replace: (...args: unknown[]) => mockReplace(...args) },
}));

describe("mobile SecureStore & auth flows", () => {
  beforeEach(() => {
    mockSecureBackingStore.clear();
    mockReplace.mockClear();
  });

  afterEach(() => {
    jest.restoreAllMocks();
  });

  it("persists mock auth sessions across cold restart and clears on expiry or sign-out", async () => {
    const firstBoot = new MockAuthAdapter();
    await firstBoot.signUp({
      email: "asha@example.com",
      password: "StrongPassword123!",
      displayName: "Asha",
    });
    await firstBoot.confirmSignUp("asha@example.com", "123456");
    const signedIn = await firstBoot.signIn({
      email: "asha@example.com",
      password: "StrongPassword123!",
    });
    expect(signedIn.userId).toMatch(/^local-/);

    const secondBoot = new MockAuthAdapter();
    const restored = await secondBoot.getCurrentSession();
    expect(restored?.email).toBe("asha@example.com");
    expect(restored?.idToken).toBe(signedIn.idToken);

    const storedRaw = mockSecureBackingStore.get("nightshield.mock.session");
    expect(storedRaw).toBeDefined();
    const expiredSession = {
      ...JSON.parse(storedRaw!),
      expiresAtEpoch: Math.floor(Date.now() / 1000) - 10,
    };
    mockSecureBackingStore.set("nightshield.mock.session", JSON.stringify(expiredSession));
    expect(await secondBoot.getCurrentSession()).toBeNull();
    expect(mockSecureBackingStore.has("nightshield.mock.session")).toBe(false);

    await secondBoot.signIn({ email: "asha@example.com", password: "StrongPassword123!" });
    await secondBoot.signOut();
    expect(await secondBoot.getCurrentSession()).toBeNull();
  });

  it("bridges SecureStore async StorageAdapter cleanly for Cognito v10", async () => {
    const devId1 = await getOrCreateDeviceId();
    const devId2 = await getOrCreateDeviceId();
    expect(devId1).toBe("dev-uuid-1234");
    expect(devId2).toBe(devId1);

    const storage = new SecureStoreCognitoStorage();
    await storage.setItem("CognitoIdentityServiceProvider.pool.LastAuthUser", "asha@example.com");
    expect(await storage.getItem("CognitoIdentityServiceProvider.pool.LastAuthUser")).toBe(
      "asha@example.com",
    );
    await storage.removeItem("CognitoIdentityServiceProvider.pool.LastAuthUser");
    expect(await storage.getItem("CognitoIdentityServiceProvider.pool.LastAuthUser")).toBeNull();
  });

  it("supports CognitoAuthAdapter token extraction and sign-out", async () => {
    const mockAuthClient = {
      fetchAuthSession: jest.fn().mockResolvedValue({
        userSub: "cog-sub-1",
        tokens: {
          idToken: {
            payload: { sub: "cog-sub-1", email: "asha@example.com", name: "Asha", exp: 1900000000 },
            toString: () => "cognito.jwt.token",
          },
        },
      }),
      signIn: jest.fn().mockResolvedValue({ isSignedIn: true, nextStep: { signInStep: "DONE" } }),
      signUp: jest.fn().mockResolvedValue({
        isSignUpComplete: false,
        nextStep: {
          signUpStep: "CONFIRM_SIGN_UP",
          codeDeliveryDetails: { destination: "a***@example.com" },
        },
      }),
      confirmSignUp: jest.fn().mockResolvedValue({ isSignUpComplete: true }),
      signOut: jest.fn().mockResolvedValue(undefined),
    };

    const adapter = new CognitoAuthAdapter(
      "ap-south-1_TestPool",
      "testclient",
      new SecureStoreCognitoStorage(),
      mockAuthClient as never,
    );
    const reg = await adapter.signUp({
      email: "asha@example.com",
      password: "StrongPassword123!",
      displayName: "Asha",
    });
    expect(reg.userConfirmed).toBe(false);
    expect(reg.deliveryHint).toBe("a***@example.com");

    const session = await adapter.signIn({
      email: "asha@example.com",
      password: "StrongPassword123!",
    });
    expect(session.userId).toBe("cog-sub-1");
    expect(session.idToken).toBe("cognito.jwt.token");
    expect(session.mode).toBe("cognito");

    await adapter.signOut();
    expect(mockAuthClient.signOut).toHaveBeenCalledTimes(1);
  });

  it("submits SignInScreen and updates authenticated session", async () => {
    const adapter = new MockAuthAdapter();
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });

    function SessionProbe() {
      const { session, isLoading } = useAuth();
      return <Text>{isLoading ? "LOADING" : session ? `AUTH:${session.email}` : "AUTH:NONE"}</Text>;
    }

    await render(
      <QueryClientProvider client={client}>
        <AuthProvider adapter={adapter}>
          <SessionProbe />
          <SignInScreen />
        </AuthProvider>
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("AUTH:NONE")).toBeTruthy();
    });

    await fireEvent.changeText(
      screen.getByPlaceholderText("asha@example.com"),
      "traveller@example.com",
    );
    await fireEvent.changeText(
      screen.getByPlaceholderText("At least 10 characters"),
      "MyPassword1234!",
    );
    await fireEvent.press(screen.getByRole("button"));

    await waitFor(() => {
      expect(screen.getByText("AUTH:traveller@example.com")).toBeTruthy();
    });
    expect(mockReplace).toHaveBeenCalledWith("/(tabs)");
  });

  it("clears session and shows expiry banner on 401 when refresh returns null", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const spyAdapter: AuthAdapter = {
      mode: "cognito",
      getCurrentSession: jest
        .fn()
        .mockResolvedValueOnce({
          userId: "sub-99",
          email: "cog@example.com",
          displayName: "Cog",
          idToken: "expired.jwt",
          expiresAtEpoch: Math.floor(Date.now() / 1000) + 300,
          mode: "cognito",
        })
        .mockResolvedValueOnce(null),
      signUp: jest.fn(),
      confirmSignUp: jest.fn(),
      signIn: jest.fn(),
      signOut: jest.fn().mockResolvedValue(undefined),
    };

    jest.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({ error: { code: "UNAUTHORIZED", message: "Expired JWT" } }),
        { status: 401, headers: { "Content-Type": "application/json" } },
      ),
    );

    await render(
      <QueryClientProvider client={client}>
        <AuthProvider adapter={spyAdapter}>
          <SignInScreen />
        </AuthProvider>
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("REDIRECT:/(tabs)")).toBeTruthy();
    });

    await act(async () => {
      await expect(
        apiFetch("/api/v1/me", { token: "expired.jwt", baseUrl: "http://127.0.0.1:8000" }),
      ).rejects.toMatchObject({ status: 401 });
    });

    await waitFor(() => {
      expect(screen.getByText("Your session expired. Please sign in again.")).toBeTruthy();
    });
  });
});
