// The last line of defence of the interface. If rendering throws, the page
// would otherwise go blank; this shows what happened and how to continue. The
// conversation is stored by the backend, so reloading loses nothing.

import { Component, type ErrorInfo, type ReactNode } from 'react';
import { StateNotice } from './StateNotice';

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  message: string | null;
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  override state: ErrorBoundaryState = { message: null };

  static getDerivedStateFromError(error: unknown): ErrorBoundaryState {
    return { message: error instanceof Error ? error.message : String(error) };
  }

  override componentDidCatch(error: unknown, info: ErrorInfo): void {
    console.error('The interface failed to render.', error, info.componentStack);
  }

  override render(): ReactNode {
    const { message } = this.state;
    if (message === null) {
      return this.props.children;
    }
    return (
      <main className="error-boundary">
        <StateNotice
          kind="error"
          title="The interface ran into a problem and cannot show this page."
          action={
            <button
              type="button"
              className="button button--primary"
              onClick={() => window.location.reload()}
            >
              Reload the page
            </button>
          }
        >
          <p>Your conversation is stored by the copilot and will be shown again after a reload.</p>
          <p className="muted small">
            Detail: <code>{message}</code>
          </p>
        </StateNotice>
      </main>
    );
  }
}
