import { useEffect, useMemo, useState, type ReactNode } from "react";
import {
  createAuthAdapter,
  type AuthAdapter,
  type AuthSession,
  type SignInInput,
  type SignUpInput,
} from "../services/authService";
import { AuthContext } from "./authContextDef";

interface AuthProviderProps {
  children: ReactNode;
  adapter?: AuthAdapter;
}

export function AuthProvider({ children, adapter }: AuthProviderProps) {
  const resolvedAdapter = useMemo(() => adapter ?? createAuthAdapter(), [adapter]);
  const [session, setSession] = useState<AuthSession | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);

  useEffect(() => {
    let active = true;
    void resolvedAdapter.getCurrentSession().then((loaded) => {
      if (active) {
        setSession(loaded);
        setIsLoading(false);
      }
    });
    return () => {
      active = false;
    };
  }, [resolvedAdapter]);

  const value = useMemo(
    () => ({
      session,
      isLoading,
      authMode: resolvedAdapter.mode,
      async signIn(input: SignInInput) {
        const next = await resolvedAdapter.signIn(input);
        setSession(next);
        return next;
      },
      async signUp(input: SignUpInput) {
        return resolvedAdapter.signUp(input);
      },
      async confirmSignUp(email: string, code: string) {
        await resolvedAdapter.confirmSignUp(email, code);
      },
      async signOut() {
        await resolvedAdapter.signOut();
        setSession(null);
      },
    }),
    [session, isLoading, resolvedAdapter],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
