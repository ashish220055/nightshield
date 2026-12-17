import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { AppState } from "react-native";
import { useQueryClient } from "@tanstack/react-query";
import type { AuthMode } from "../config/env";
import { setUnauthorizedListener } from "../services/apiClient";
import {
  createAuthAdapter,
  type AuthAdapter,
  type AuthSession,
  type SignInInput,
  type SignUpInput,
} from "../services/authService";
import { stopBackgroundTracking } from "../services/locationTracking";
import { deregisterPushOnSignOut } from "../services/pushNotifications";

export interface AuthContextValue {
  session: AuthSession | null;
  isLoading: boolean;
  authMode: AuthMode;
  sessionExpiredNotice: string | null;
  clearExpiredNotice: () => void;
  refreshSession: () => Promise<AuthSession | null>;
  signIn: (input: SignInInput) => Promise<AuthSession>;
  signUp: (input: SignUpInput) => Promise<{ userConfirmed: boolean; deliveryHint?: string }>;
  confirmSignUp: (email: string, code: string) => Promise<void>;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

interface AuthProviderProps {
  children: ReactNode;
  adapter?: AuthAdapter;
}

export function AuthProvider({ children, adapter }: AuthProviderProps) {
  const authAdapter = useMemo(() => adapter ?? createAuthAdapter(), [adapter]);
  const queryClient = useQueryClient();

  const [session, setSession] = useState<AuthSession | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [sessionExpiredNotice, setSessionExpiredNotice] = useState<string | null>(null);

  const refreshSession = useCallback(async () => {
    try {
      const current = await authAdapter.getCurrentSession();
      setSession(current);
      if (!current) {
        queryClient.clear();
      }
      return current;
    } catch {
      setSession(null);
      queryClient.clear();
      return null;
    }
  }, [authAdapter, queryClient]);

  useEffect(() => {
    let active = true;
    void (async () => {
      try {
        const current = await authAdapter.getCurrentSession();
        if (active) {
          setSession(current);
        }
      } finally {
        if (active) {
          setIsLoading(false);
        }
      }
    })();

    return () => {
      active = false;
    };
  }, [authAdapter]);

  useEffect(() => {
    const subscription = AppState.addEventListener("change", (nextState) => {
      if (nextState === "active") {
        void refreshSession();
      }
    });
    return () => subscription.remove();
  }, [refreshSession]);

  useEffect(() => {
    setUnauthorizedListener(() => {
      void (async () => {
        const refreshed = await refreshSession();
        if (!refreshed) {
          await stopBackgroundTracking();
          await authAdapter.signOut().catch(() => undefined);
          setSession(null);
          queryClient.clear();
          setSessionExpiredNotice("Your session expired. Please sign in again.");
        }
      })();
    });

    return () => setUnauthorizedListener(null);
  }, [authAdapter, queryClient, refreshSession]);

  const signIn = useCallback(
    async (input: SignInInput) => {
      const next = await authAdapter.signIn(input);
      queryClient.clear();
      setSessionExpiredNotice(null);
      setSession(next);
      return next;
    },
    [authAdapter, queryClient],
  );

  const signUp = useCallback(
    (input: SignUpInput) => authAdapter.signUp(input),
    [authAdapter],
  );

  const confirmSignUp = useCallback(
    (email: string, code: string) => authAdapter.confirmSignUp(email, code),
    [authAdapter],
  );

  const signOut = useCallback(async () => {
    const activeToken = session?.idToken;
    await stopBackgroundTracking();
    if (activeToken) {
      await deregisterPushOnSignOut(activeToken);
    }
    await authAdapter.signOut();
    setSession(null);
    setSessionExpiredNotice(null);
    queryClient.clear();
  }, [authAdapter, queryClient, session?.idToken]);

  const value = useMemo<AuthContextValue>(
    () => ({
      session,
      isLoading,
      authMode: authAdapter.mode,
      sessionExpiredNotice,
      clearExpiredNotice: () => setSessionExpiredNotice(null),
      refreshSession,
      signIn,
      signUp,
      confirmSignUp,
      signOut,
    }),
    [
      session,
      isLoading,
      authAdapter.mode,
      sessionExpiredNotice,
      refreshSession,
      signIn,
      signUp,
      confirmSignUp,
      signOut,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
