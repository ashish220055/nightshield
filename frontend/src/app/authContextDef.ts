import { createContext, useContext } from "react";
import type { AuthSession, SignInInput, SignUpInput } from "../services/authService";

export interface AuthContextValue {
  session: AuthSession | null;
  isLoading: boolean;
  authMode: "mock" | "cognito";
  signIn(input: SignInInput): Promise<AuthSession>;
  signUp(input: SignUpInput): Promise<{ userConfirmed: boolean; deliveryHint?: string }>;
  confirmSignUp(email: string, code: string): Promise<void>;
  signOut(): Promise<void>;
}

export const AuthContext = createContext<AuthContextValue | null>(null);

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within AuthProvider.");
  }
  return ctx;
}
