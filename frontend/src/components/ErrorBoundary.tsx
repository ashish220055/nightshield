import { Component, type ErrorInfo, type ReactNode } from "react";

interface Props {
  children: ReactNode;
}

interface State {
  hasError: boolean;
}

export class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false };

  static getDerivedStateFromError(): State {
    return { hasError: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("Unhandled UI error:", error.message, info.componentStack);
  }

  render(): ReactNode {
    if (this.state.hasError) {
      return (
        <main className="ns-container">
          <section className="ns-card" role="alert">
            <h1>Something went wrong</h1>
            <p className="ns-muted">
              An unexpected display error occurred. Reload the page to continue.
            </p>
            <button
              type="button"
              className="ns-button"
              onClick={() => window.location.reload()}
            >
              Reload NightShield
            </button>
          </section>
        </main>
      );
    }

    return this.props.children;
  }
}
