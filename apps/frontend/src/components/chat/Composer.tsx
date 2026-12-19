// The message input. Enter sends the message; Shift and Enter adds a line.

import { useState, type FormEvent, type KeyboardEvent } from 'react';
import { Icon } from '../icons/Icon';

// The backend rejects longer messages.
const MAX_MESSAGE_LENGTH = 4000;

interface ComposerProps {
  /** True while a run is in flight; one request is handled at a time. */
  busy: boolean;
  onSend: (message: string) => void;
}

export function Composer({ busy, onSend }: ComposerProps) {
  const [text, setText] = useState('');
  const message = text.trim();
  const canSend = message !== '' && !busy;

  const send = (): void => {
    if (canSend) {
      onSend(message);
      setText('');
    }
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    send();
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>): void => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      send();
    }
  };

  return (
    <form className="composer" onSubmit={handleSubmit}>
      <label className="visually-hidden" htmlFor="composer-input">
        Request to the copilot
      </label>
      <textarea
        id="composer-input"
        className="composer__input"
        rows={2}
        maxLength={MAX_MESSAGE_LENGTH}
        value={text}
        placeholder="Ask about alarms, assets or procedures"
        aria-describedby="composer-hint"
        onChange={(event) => setText(event.target.value)}
        onKeyDown={handleKeyDown}
      />
      <button type="submit" className="button button--primary" disabled={!canSend}>
        <Icon name="send" />
        Send
      </button>
      <p id="composer-hint" className="composer__hint muted small">
        {busy
          ? 'The copilot is working on the current request.'
          : 'Enter sends. Shift and Enter adds a line.'}
      </p>
    </form>
  );
}
