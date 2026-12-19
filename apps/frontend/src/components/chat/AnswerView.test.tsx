import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { answer, evidence } from '../../test/fixtures/acceptanceRun';
import { draftAnswer } from '../../test/fixtures/scenarios';
import { first } from '../../test/helpers';
import { AnswerView } from './AnswerView';

function renderAnswer(onCitationSelect = vi.fn()) {
  render(<AnswerView answer={answer} evidence={evidence} onCitationSelect={onCitationSelect} />);
  return onCitationSelect;
}

describe('AnswerView', () => {
  it('shows every part of the structured answer', () => {
    renderAnswer();

    expect(screen.getByText(/raised 47 high-severity alarms/)).toBeInTheDocument();
    for (const title of [
      'Findings',
      'Contributing factors',
      'Recommended actions',
      'How the documents influenced the recommendation',
      'Conflicts',
      'Confidence',
    ]) {
      expect(screen.getByRole('heading', { name: title })).toBeInTheDocument();
    }
    expect(screen.getByText('Medium')).toBeInTheDocument();
    expect(screen.getByText('The documents contain a superseded revision.')).toBeInTheDocument();
    expect(screen.getByText(/by fixed rules, without a language model/)).toBeInTheDocument();
  });

  it('leaves out sections that have nothing to show', () => {
    renderAnswer();

    expect(screen.queryByRole('heading', { name: 'Gaps' })).not.toBeInTheDocument();
  });

  it('shows the citation markers of each statement', () => {
    renderAnswer();
    const action = screen.getByText('Check the suction strainer differential pressure.');
    const statement = action.closest('li');
    if (statement === null) {
      throw new Error('The statement is not a list item');
    }

    const markers = within(statement).getAllByRole('button');

    expect(markers.map((marker) => marker.textContent)).toEqual(['T7', 'D2']);
    expect(markers[0]).toHaveAccessibleName(
      'Source T7: alarm-management.get_operator_recommendations',
    );
    expect(markers[1]).toHaveAccessibleName(
      'Source D2: TSG-PUMP-002 rev A, section "3.1 Cavitation" (tsg-pump-002.md, lines 31-44)',
    );
  });

  it('tells a citation of a tool result apart from a citation of a document', () => {
    renderAnswer();

    const tool = screen.getAllByRole('button', { name: /^Source T7:/ })[0];
    const document = screen.getAllByRole('button', { name: /^Source D2:/ })[0];

    expect(tool).toHaveClass('citation--tool');
    expect(tool).not.toHaveClass('citation--document');
    expect(document).toHaveClass('citation--document');
    expect(document).not.toHaveClass('citation--tool');
  });

  it('reports the citation that was clicked', async () => {
    const onCitationSelect = renderAnswer();

    await userEvent.click(first(screen.getAllByRole('button', { name: /^Source D1:/ })));

    expect(onCitationSelect).toHaveBeenCalledExactlyOnceWith('D1');
  });

  it('marks a statement that no evidence supports, and only that one', () => {
    renderAnswer();

    const badges = screen.getAllByText('Unsupported by evidence');

    expect(badges).toHaveLength(1);
    expect(badges[0]?.closest('li')).toHaveTextContent(
      'The standby pump may have been unavailable during the period.',
    );
  });

  it('shows a citation without evidence as text that cannot be followed', () => {
    render(
      <AnswerView
        answer={{ ...answer, summary: { text: 'Claim.', citations: ['T99'], supported: true } }}
        evidence={evidence}
        onCitationSelect={vi.fn()}
      />,
    );

    expect(screen.getByText('T99').tagName).toBe('SPAN');
    expect(screen.queryByRole('button', { name: /T99/ })).not.toBeInTheDocument();
  });

  it('lists the gaps and renders a draft as a reviewable block of plain text', () => {
    const { container } = render(
      <AnswerView answer={draftAnswer} evidence={null} onCitationSelect={vi.fn()} />,
    );

    expect(screen.getByRole('heading', { name: 'Gaps' })).toBeInTheDocument();
    expect(screen.getByText(/waiting for your approval/)).toBeInTheDocument();

    const draft = screen.getByRole('region', {
      name: 'GitHub issue draft: Recurring high alarms on Boiler Feed Pump 101',
    });
    expect(within(draft).getByText('For review. Nothing has been sent.')).toBeInTheDocument();
    expect(within(draft).getByText('pump')).toBeInTheDocument();
    expect(draft.querySelector('pre')).toHaveTextContent('## Summary');
    expect(draft.querySelector('pre')).toHaveTextContent('<img src=x onerror="alert(1)">');
    expect(container.querySelector('img')).toBeNull();
  });
});
