import {
  AuthenticationDetails,
  CognitoUser,
  CognitoUserAttribute,
  CognitoUserPool,
} from "amazon-cognito-identity-js";

export interface AuthSession {
  userId: string;
  email: string;
  displayName: string;
  idToken: string;
  expiresAtEpoch: number;
  mode: "mock" | "cognito";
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
  readonly mode: "mock" | "cognito";
  getCurrentSession(): Promise<AuthSession | null>;
  signUp(input: SignUpInput): Promise<{ userConfirmed: boolean; deliveryHint?: string }>;
  confirmSignUp(email: string, code: string): Promise<void>;
  signIn(input: SignInInput): Promise<AuthSession>;
  signOut(): Promise<void>;
}

const SESSION_STORAGE_KEY = "nightshield.local.session";
const MOCK_USERS_KEY = "nightshield.local.users";

function encodeBase64Url(value: string): string {
  const bytes = new TextEncoder().encode(value);
  let binary = "";
  for (const b of bytes) {
    binary += String.fromCharCode(b);
  }
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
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

  private readUsers(): Record<string, StoredMockUser> {
    try {
      const raw = localStorage.getItem(MOCK_USERS_KEY);
      return raw ? (JSON.parse(raw) as Record<string, StoredMockUser>) : {};
    } catch {
      return {};
    }
  }

  private writeUsers(users: Record<string, StoredMockUser>): void {
    try {
      localStorage.setItem(MOCK_USERS_KEY, JSON.stringify(users));
    } catch {
      // Ignore storage quota issues in restricted browser contexts.
    }
  }

  async getCurrentSession(): Promise<AuthSession | null> {
    try {
      const raw = sessionStorage.getItem(SESSION_STORAGE_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw) as AuthSession;
      if (Date.now() / 1000 >= parsed.expiresAtEpoch) {
        sessionStorage.removeItem(SESSION_STORAGE_KEY);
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
    const users = this.readUsers();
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
    this.writeUsers(users);
    return {
      userConfirmed: false,
      deliveryHint: "Mock verification code: use 123456",
    };
  }

  async confirmSignUp(email: string, code: string): Promise<void> {
    const normalized = email.trim().toLowerCase();
    const users = this.readUsers();
    const user = users[normalized];
    if (!user) {
      throw new Error("Account not found.");
    }
    if (code.trim() !== "123456") {
      throw new Error("Invalid verification code (hint for local mock mode: 123456).");
    }
    user.confirmed = true;
    this.writeUsers(users);
  }

  async signIn(input: SignInInput): Promise<AuthSession> {
    const email = input.email.trim().toLowerCase();
    const users = this.readUsers();
    const existing = users[email];

    // Allow first-time demo convenience or previously signed-up user.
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
      this.writeUsers(users);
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
    sessionStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(session));
    return session;
  }

  async signOut(): Promise<void> {
    sessionStorage.removeItem(SESSION_STORAGE_KEY);
  }
}

export class CognitoAuthAdapter implements AuthAdapter {
  public readonly mode = "cognito" as const;
  private readonly userPool: CognitoUserPool;

  constructor(userPoolId: string, clientId: string) {
    this.userPool = new CognitoUserPool({
      UserPoolId: userPoolId,
      ClientId: clientId,
    });
  }

  async getCurrentSession(): Promise<AuthSession | null> {
    const cognitoUser = this.userPool.getCurrentUser();
    if (!cognitoUser) return null;

    return new Promise((resolve) => {
      cognitoUser.getSession((err: Error | null, session: { isValid(): boolean; getIdToken(): { getJwtToken(): string; getExpiration(): number; payload: Record<string, unknown> } } | null) => {
        if (err || !session || !session.isValid()) {
          resolve(null);
          return;
        }
        const idToken = session.getIdToken();
        const payload = idToken.payload;
        resolve({
          userId: String(payload.sub ?? ""),
          email: String(payload.email ?? ""),
          displayName: String(payload.name ?? payload.email ?? "Traveller"),
          idToken: idToken.getJwtToken(),
          expiresAtEpoch: idToken.getExpiration(),
          mode: "cognito",
        });
      });
    });
  }

  async signUp(input: SignUpInput): Promise<{ userConfirmed: boolean; deliveryHint?: string }> {
    const attributes = [
      new CognitoUserAttribute({ Name: "email", Value: input.email.trim() }),
      new CognitoUserAttribute({ Name: "name", Value: input.displayName.trim() }),
    ];
    return new Promise((resolve, reject) => {
      this.userPool.signUp(input.email.trim(), input.password, attributes, [], (err, result) => {
        if (err || !result) {
          reject(err ?? new Error("Sign-up failed."));
          return;
        }
        resolve({
          userConfirmed: result.userConfirmed,
          deliveryHint: result.codeDeliveryDetails?.Destination,
        });
      });
    });
  }

  async confirmSignUp(email: string, code: string): Promise<void> {
    const user = new CognitoUser({ Username: email.trim(), Pool: this.userPool });
    return new Promise((resolve, reject) => {
      user.confirmRegistration(code.trim(), true, (err) => {
        if (err) {
          reject(err);
          return;
        }
        resolve();
      });
    });
  }

  async signIn(input: SignInInput): Promise<AuthSession> {
    const user = new CognitoUser({ Username: input.email.trim(), Pool: this.userPool });
    const authDetails = new AuthenticationDetails({
      Username: input.email.trim(),
      Password: input.password,
    });

    return new Promise((resolve, reject) => {
      user.authenticateUser(authDetails, {
        onSuccess: (session) => {
          const idToken = session.getIdToken();
          const payload = idToken.payload;
          resolve({
            userId: String(payload.sub ?? ""),
            email: String(payload.email ?? input.email),
            displayName: String(payload.name ?? payload.email ?? "Traveller"),
            idToken: idToken.getJwtToken(),
            expiresAtEpoch: idToken.getExpiration(),
            mode: "cognito",
          });
        },
        onFailure: (err: Error) => {
          reject(err);
        },
      });
    });
  }

  async signOut(): Promise<void> {
    this.userPool.getCurrentUser()?.signOut();
  }
}

export function createAuthAdapter(): AuthAdapter {
  const mode = import.meta.env.VITE_AUTH_MODE ?? "mock";
  const poolId = import.meta.env.VITE_COGNITO_USER_POOL_ID ?? "";
  const clientId = import.meta.env.VITE_COGNITO_CLIENT_ID ?? "";

  if (mode === "cognito" && poolId && clientId) {
    return new CognitoAuthAdapter(poolId, clientId);
  }
  return new MockAuthAdapter();
}
