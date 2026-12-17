import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../app/authContextDef";
import { OfflineBanner } from "./OfflineBanner";

interface LayoutProps {
  children: ReactNode;
}

export function Layout({ children }: LayoutProps) {
  const { session } = useAuth();

  return (
    <div>
      <header className="ns-header">
        <div className="ns-container ns-header-inner">
          <Link to="/" className="ns-brand">
            <img src="/shield-icon.svg" alt="" width={28} height={28} />
            <span>NightShield</span>
          </Link>
          <nav className="ns-nav" aria-label="Primary navigation">
            <Link to="/">Overview</Link>
            {session ? (
              <>
                <Link to="/journeys">Journeys</Link>
                <Link to="/contacts">Contacts</Link>
                <Link to="/account">Account</Link>
              </>
            ) : (
              <>
                <Link to="/sign-in">Sign in</Link>
                <Link to="/sign-up">Sign up</Link>
              </>
            )}
          </nav>
        </div>
      </header>

      <main className="ns-container">
        <OfflineBanner />
        {children}
      </main>
    </div>
  );
}
