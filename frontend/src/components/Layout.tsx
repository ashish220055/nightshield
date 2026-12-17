import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { OfflineBanner } from "./OfflineBanner";

interface LayoutProps {
  children: ReactNode;
}

export function Layout({ children }: LayoutProps) {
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
