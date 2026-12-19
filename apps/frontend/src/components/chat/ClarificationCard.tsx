// A question the copilot asks before it can plan, with suggested replies
// that are sent as the next message when chosen.

import type { Clarification } from '../../api/types';
import { Icon } from '../icons/Icon';

interface ClarificationCardProps {
  clarification: Clarification;
  /** True while another run is in flight, when no new message can be sent. */
  disabled: boolean;
  onPromptSelect: (message: string) => void;
}

export function ClarificationCard({
  clarification,
  disabled,
  onPromptSelect,
}: ClarificationCardProps) {
  return (
    <section className="clarification" aria-label="Clarification needed">
      <p className="clarification__question">
        <Icon name="info" size={18} />
        <span>{clarification.question}</span>
      </p>
      {clarification.suggestions.length > 0 && (
        <ul className="prompt-list" aria-label="Suggested replies">
          {clarification.suggestions.map((suggestion) => (
            <li key={suggestion}>
              <button
                type="button"
                className="prompt"
                disabled={disabled}
                onClick={() => onPromptSelect(suggestion)}
              >
                {suggestion}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
