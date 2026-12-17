import { createBrowserRouter } from "react-router-dom";
import { Layout } from "../components/Layout";
import { AccountPage } from "../pages/AccountPage";
import { ContactsPage } from "../pages/ContactsPage";
import { JourneyDetailPage } from "../pages/JourneyDetailPage";
import { JourneysPage } from "../pages/JourneysPage";
import { LandingPage } from "../pages/LandingPage";
import { NotFoundPage } from "../pages/NotFoundPage";
import { PublicSharePage } from "../pages/PublicSharePage";
import { SignInPage } from "../pages/SignInPage";
import { SignUpPage } from "../pages/SignUpPage";
import { ProtectedRoute } from "./ProtectedRoute";

export const router = createBrowserRouter([
  {
    path: "/",
    element: (
      <Layout>
        <LandingPage />
      </Layout>
    ),
  },
  {
    path: "/sign-in",
    element: (
      <Layout>
        <SignInPage />
      </Layout>
    ),
  },
  {
    path: "/sign-up",
    element: (
      <Layout>
        <SignUpPage />
      </Layout>
    ),
  },
  {
    path: "/account",
    element: (
      <Layout>
        <ProtectedRoute>
          <AccountPage />
        </ProtectedRoute>
      </Layout>
    ),
  },
  {
    path: "/contacts",
    element: (
      <Layout>
        <ProtectedRoute>
          <ContactsPage />
        </ProtectedRoute>
      </Layout>
    ),
  },
  {
    path: "/journeys",
    element: (
      <Layout>
        <ProtectedRoute>
          <JourneysPage />
        </ProtectedRoute>
      </Layout>
    ),
  },
  {
    path: "/journeys/:id",
    element: (
      <Layout>
        <ProtectedRoute>
          <JourneyDetailPage />
        </ProtectedRoute>
      </Layout>
    ),
  },
  {
    path: "/share/:token",
    element: (
      <Layout>
        <PublicSharePage />
      </Layout>
    ),
  },
  {
    path: "*",
    element: (
      <Layout>
        <NotFoundPage />
      </Layout>
    ),
  },
]);
