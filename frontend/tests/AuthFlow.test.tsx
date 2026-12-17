import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it } from "vitest";
import { AuthProvider } from "../src/app/AuthContext";
import { ProtectedRoute } from "../src/app/ProtectedRoute";
import { MockAuthAdapter } from "../src/services/authService";
import { SignInPage } from "../src/pages/SignInPage";
import { SignUpPage } from "../src/pages/SignUpPage";

function renderAuthRouter(initialPath: string, adapter: MockAuthAdapter) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <AuthProvider adapter={adapter}>
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={[initialPath]}>
          <Routes>
            <Route path="/sign-in" element={<SignInPage />} />
            <Route path="/sign-up" element={<SignUpPage />} />
            <Route
              path="/account"
              element={
                <ProtectedRoute>
                  <div>Protected Account Area</div>
                </ProtectedRoute>
              }
            />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    </AuthProvider>,
  );
}

describe("Auth flow", () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
  });

  it("redirects unauthenticated users from protected route to sign-in", async () => {
    renderAuthRouter("/account", new MockAuthAdapter());

    await waitFor(() => {
      expect(screen.getByText(/Sign in to NightShield/i)).toBeInTheDocument();
    });
  });

  it("supports sign-up, rejects bad code, confirms, and signs in", async () => {
    const adapter = new MockAuthAdapter();
    renderAuthRouter("/sign-up", adapter);

    fireEvent.change(screen.getByLabelText(/Display Name/i), { target: { value: "Asha" } });
    fireEvent.change(screen.getByLabelText(/^Email$/i), {
      target: { value: "asha@example.com" },
    });
    fireEvent.change(screen.getByLabelText(/Password/i), {
      target: { value: "StrongPass#2026" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Create account/i }));

    await waitFor(() => {
      expect(screen.getByText(/Verify your email/i)).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/Verification Code/i), { target: { value: "000000" } });
    fireEvent.click(screen.getByRole("button", { name: /Verify email/i }));

    await waitFor(() => {
      expect(screen.getByText(/Invalid verification code/i)).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/Verification Code/i), { target: { value: "123456" } });
    fireEvent.click(screen.getByRole("button", { name: /Verify email/i }));

    await waitFor(() => {
      expect(screen.getByText(/Sign in to NightShield/i)).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/^Email$/i), {
      target: { value: "asha@example.com" },
    });
    fireEvent.change(screen.getByLabelText(/Password/i), {
      target: { value: "StrongPass#2026" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Sign in$/i }));

    await waitFor(() => {
      expect(screen.getByText("Protected Account Area")).toBeInTheDocument();
    });
  });
});
