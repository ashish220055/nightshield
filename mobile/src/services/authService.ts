import {
  CognitoAuth,
  type StorageAdapter,
} from "amazon-cognito-identity-js";
import { getAuthConfig, type AuthMode } from "../config/env";
import {
  deleteSecureItem,
  getSecureItem,
  SecureStoreCognitoStorage,
  setSecureItem,
} from "./secureStorage";

export interface AuthSession {
  userId: string;
  email: string;
  displayName: string;
  idToken: string;
  expiresAtEpoch: number;
  mode: AuthMode;
}

export interface SignUpInput {
  email: string;
  password: string;
  displayName: string;
}

export interface SignInInput {
  email: string;
  password: string;
}

export interface AuthAdapter {
  readonly mode: AuthMode;
  getCurrentSession(options?: { forceRefresh?: boolean }): Promise<AuthSession | null>;
  signUp(input: SignUpInput): Promise<{ userConfirmed: boolean; deliveryHint?: string }>;
  confirmSignUp(email: string, code: string): Promise<void>;
  signIn(input: SignInInput): Promise<AuthSession>;
  signOut(): Promise<void>;
}

const MOCK_SESSION_KEY = "nightshield.mock.session";
const MOCK_USERS_KEY = "nightshield.mock.users";

function encodeBase64Url(value: string): string {
  const bytes = new TextEncoder().encode(value);
  const chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
  let result = "";
  for (let i = 0; i < bytes.length; i += 3) {
    const b0 = bytes[i];
    const b1 = i + 1 < bytes.length ? bytes[i + 1] : 0;
    const b2 = i + 2 < bytes.length ? bytes[i + 2] : 0;
    const triplet = (b0 << 16) | (b1 << 8) | b2;
    result += chars[(triplet >> 18) & 0x3f];
    result += chars[(triplet >> 12) & 0x3f];
    if (i + 1 < bytes.length) result += chars[(triplet >> 6) & 0x3f];
    if (i + 2 < bytes.length) result += chars[triplet & 0x3f];
  }
  return result;
}

function makeLocalToken(userId: string, email: string, displayName: string, exp: number): string {
  const payload = JSON.stringify({ sub: userId, email, name: displayName, exp });
  return `local.${encodeBase64Url(payload)}`;
}

interface StoredMockUser {
  userId: string;
  email: string;
  displayName: string;
  password: string;
  confirmed: boolean;
}

export class MockAuthAdapter implements AuthAdapter {
  public readonly mode = "mock" as const;

  private async readUsers(): Promise<Record<string, StoredMockUser>> {
    const raw = await getSecureItem(MOCK_USERS_KEY);
    if (!raw) return {};
    try {
      return JSON.parse(raw) as Record<string, StoredMockUser>;
    } catch {
      return {};
    }
  }

  private async writeUsers(users: Record<string, StoredMockUser>): Promise<void> {
    await setSecureItem(MOCK_USERS_KEY, JSON.stringify(users));
  }

  async getCurrentSession(): Promise<AuthSession | null> {
    const raw = await getSecureItem(MOCK_SESSION_KEY);
    if (!raw) return null;
    try {
      const parsed = JSON.parse(raw) as AuthSession;
      if (Date.now() / 1000 >= parsed.expiresAtEpoch) {
        await deleteSecureItem(MOCK_SESSION_KEY);
        return null;
      }
      return parsed;
    } catch {
      return null;
    }
  }

  async signUp(input: SignUpInput): Promise<{ userConfirmed: boolean; deliveryHint?: string }> {
    const email = input.email.trim().toLowerCase();
    if (!email || input.password.length < 10) {
      throw new Error("Enter a valid email and a password of at least 10 characters.");
    }
    const users = await this.readUsers();
    if (users[email]) {
      throw new Error("An account with this email already exists in local mock mode.");
    }
    const userId = `local-${encodeBase64Url(email).slice(0, 16)}`;
    users[email] = {
      userId,
      email,
      displayName: input.displayName.trim() || email.split("@")[0],
      password: input.password,
      confirmed: false,
    };
    await this.writeUsers(users);
    return {
      userConfirmed: false,
      deliveryHint: "Mock verification code: use 123456",
    };
  }

  async confirmSignUp(email: string, code: string): Promise<void> {
    const normalized = email.trim().toLowerCase();
    const users = await this.readUsers();
    const user = users[normalized];
    if (!user) {
      throw new Error("Account not found.");
    }
    if (code.trim() !== "123456") {
      throw new Error("Invalid verification code (hint for local mock mode: 123456).");
    }
    user.confirmed = true;
    await this.writeUsers(users);
  }

  async signIn(input: SignInInput): Promise<AuthSession> {
    const email = input.email.trim().toLowerCase();
    const users = await this.readUsers();
    const existing = users[email];

    const user: StoredMockUser = existing ?? {
      userId: `local-${encodeBase64Url(email).slice(0, 16)}`,
      email,
      displayName: email.split("@")[0] || "Traveller",
      password: input.password,
      confirmed: true,
    };

    if (existing && (!existing.confirmed || existing.password !== input.password)) {
      throw new Error(
        !existing.confirmed
          ? "Please confirm your email code (123456 in mock mode) before signing in."
          : "Incorrect email or password.",
      );
    }

    if (!existing) {
      if (input.password.length < 10) {
        throw new Error("Password must be at least 10 characters.");
      }
      users[email] = user;
      await this.writeUsers(users);
    }

    const exp = Math.floor(Date.now() / 1000) + 3600;
    const session: AuthSession = {
      userId: user.userId,
      email: user.email,
      displayName: user.displayName,
      idToken: makeLocalToken(user.userId, user.email, user.displayName, exp),
      expiresAtEpoch: exp,
      mode: "mock",
    };
    await setSecureItem(MOCK_SESSION_KEY, JSON.stringify(session));
    return session;
  }

  async signOut(): Promise<void> {
    await deleteSecureItem(MOCK_SESSION_KEY);
  }
}

export class CognitoAuthAdapter implements AuthAdapter {
  public readonly mode = "cognito" as const;
  private readonly auth: CognitoAuth;

  constructor(
    userPoolId: string,
    clientId: string,
    storage: StorageAdapter = new SecureStoreCognitoStorage(),
    authClient?: CognitoAuth,
  ) {
    this.auth =
      authClient ??
      new CognitoAuth(
        {
          userPoolId,
          clientId,
          tokenStorage: storage,
          tokenRefreshThreshold: 60,
        },
        undefined,
        false,
      );
  }

  async getCurrentSession(options?: { forceRefresh?: boolean }): Promise<AuthSession | null> {
    try {
      const session = await this.auth.fetchAuthSession(options);
      const idToken = session.tokens?.idToken;
      if (!idToken) return null;
      const payload = idToken.payload;
      const exp = typeof payload.exp === "number" ? payload.exp : 0;
      return {
        userId: String(payload.sub ?? session.userSub ?? ""),
        email: String(payload.email ?? ""),
        displayName: String(payload.name ?? payload.email ?? "Traveller"),
        idToken: idToken.toString(),
        expiresAtEpoch: exp,
        mode: "cognito",
      };
    } catch {
      return null;
    }
  }

  async signUp(input: SignUpInput): Promise<{ userConfirmed: boolean; deliveryHint?: string }> {
    const result = await this.auth.signUp({
      username: input.email.trim(),
      password: input.password,
      options: {
        userAttributes: {
          email: input.email.trim(),
          name: input.displayName.trim(),
        },
      },
    });
    const nextStep = result.nextStep;
    const deliveryHint =
      nextStep.signUpStep === "CONFIRM_SIGN_UP"
        ? nextStep.codeDeliveryDetails?.destination
        : undefined;
    return {
      userConfirmed: result.isSignUpComplete,
      deliveryHint,
    };
  }

  async confirmSignUp(email: string, code: string): Promise<void> {
    await this.auth.confirmSignUp({
      username: email.trim(),
      confirmationCode: code.trim(),
    });
  }

  async signIn(input: SignInInput): Promise<AuthSession> {
    const result = await this.auth.signIn({
      username: input.email.trim(),
      password: input.password,
    });
    if (!result.isSignedIn) {
      throw new Error(`Additional sign-in step required (${result.nextStep.signInStep}).`);
    }
    const session = await this.getCurrentSession();
    if (!session) {
      throw new Error("Sign-in succeeded but Cognito session tokens were unavailable.");
    }
    return session;
  }

  async signOut(): Promise<void> {
    await this.auth.signOut();
  }
}

export function createAuthAdapter(): AuthAdapter {
  const { mode, userPoolId, clientId } = getAuthConfig();
  if (mode === "cognito" && userPoolId && clientId) {
    return new CognitoAuthAdapter(userPoolId, clientId);
  }
  return new MockAuthAdapter();
}
