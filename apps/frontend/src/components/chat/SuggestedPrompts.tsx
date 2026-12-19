// The example requests offered before the first message, as configured by
// the backend.

import type { AppConfig } from '../../api/types';
import type { Resource } from '../../hooks/useResource';
import { StateNotice } from '../common/StateNotice';

interface SuggestedPromptsProps {
  config: Resource<AppConfig>;
  disabled: boolean;
  onPromptSelect: (message: string) => void;
}

export function SuggestedPrompts({ config, disabled, onPromptSelect }: SuggestedPromptsProps) {
  if (config.status === 'loading') {
    return <StateNotice kind="loading" title="Loading example requests" />;
  }
  if (config.status === 'error') {
    return (
      <StateNotice kind="error" title="Example requests could not be loaded">
        {config.message}
      </StateNotice>
    );
  }
  if (config.data.example_requests.length === 0) {
    return <StateNotice kind="empty" title="No example requests are configured" />;
  }
  return (
    <section className="suggestions" aria-labelledby="suggestions-title">
      <h4 id="suggestions-title">Example requests</h4>
      <ul className="prompt-list">
        {config.data.example_requests.map((example) => (
          <li key={example}>
            <button
              type="button"
              className="prompt"
              disabled={disabled}
              onClick={() => onPromptSelect(example)}
            >
              {example}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
