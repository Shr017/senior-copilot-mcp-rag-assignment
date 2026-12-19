// The example requests offered before the first message, as configured by
// the backend.

import type { AppConfig } from '../../api/types';
import type { Resource } from '../../hooks/useResource';
import { StateNotice } from '../common/StateNotice';
import { Icon } from '../icons/Icon';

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
        {config.data.example_requests.map((example, index) => (
          <li key={example}>
            <button
              type="button"
              className="prompt prompt--numbered"
              disabled={disabled}
              onClick={() => onPromptSelect(example)}
            >
              <span className="prompt__number mono" aria-hidden="true">
                {String(index + 1).padStart(2, '0')}
              </span>
              <span className="prompt__text">{example}</span>
              <Icon name="arrow-right" />
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
