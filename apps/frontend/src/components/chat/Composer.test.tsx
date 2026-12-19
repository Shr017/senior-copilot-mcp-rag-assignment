import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { Composer } from './Composer';

function renderComposer(busy = false) {
  const onSend = vi.fn();
  render(<Composer busy={busy} onSend={onSend} />);
  return { onSend, input: screen.getByRole('textbox', { name: 'Request to the copilot' }) };
}

describe('Composer', () => {
  it('sends the trimmed message on Enter and clears the input', async () => {
    const { onSend, input } = renderComposer();

    await userEvent.type(input, '  Which alarms recur?  {Enter}');

    expect(onSend).toHaveBeenCalledExactlyOnceWith('Which alarms recur?');
    expect(input).toHaveValue('');
  });

  it('sends with the button', async () => {
    const { onSend, input } = renderComposer();

    await userEvent.type(input, 'Hello');
    await userEvent.click(screen.getByRole('button', { name: 'Send' }));

    expect(onSend).toHaveBeenCalledExactlyOnceWith('Hello');
  });

  it('adds a line on Shift and Enter', async () => {
    const { onSend, input } = renderComposer();

    await userEvent.type(input, 'one{Shift>}{Enter}{/Shift}two');

    expect(onSend).not.toHaveBeenCalled();
    expect(input).toHaveValue('one\ntwo');
  });

  it('does not send an empty message', async () => {
    const { onSend, input } = renderComposer();

    await userEvent.type(input, '   {Enter}');

    expect(onSend).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Send' })).toBeDisabled();
  });

  it('does not send while a run is in flight, and keeps the draft', async () => {
    const { onSend, input } = renderComposer(true);

    await userEvent.type(input, 'Next question{Enter}');

    expect(onSend).not.toHaveBeenCalled();
    expect(input).toHaveValue('Next question');
    expect(screen.getByRole('button', { name: 'Send' })).toBeDisabled();
    expect(screen.getByText('The copilot is working on the current request.')).toBeInTheDocument();
  });
});
