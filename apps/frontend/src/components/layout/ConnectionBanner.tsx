// Shown across the top when the backend does not answer, with a retry.

import { Icon } from '../icons/Icon';
import './ConnectionBanner.css';

interface ConnectionBannerProps {
  /** What the failed request reported. */
  message: string;
  onRetry: () => void;
}

export function ConnectionBanner({ message, onRetry }: ConnectionBannerProps) {
  return (
    <div className="connection-banner" role="alert">
      <Icon name="alert" size={18} />
      <p className="connection-banner__text">
        <strong>The copilot backend is not reachable.</strong> {message}
      </p>
      <button type="button" className="button" onClick={onRetry}>
        <Icon name="refresh" />
        Try again
      </button>
    </div>
  );
}
