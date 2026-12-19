import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import type { RunView } from '../../state/runState';
import { events } from '../../test/fixtures/acceptanceRun';
import { clarificationEvents } from '../../test/fixtures/scenarios';
import { runAfter } from '../../test/helpers';
import { EvidencePanel } from './EvidencePanel';

const run = runAfter(events);

function renderPanel(shown: RunView | null, highlightedId: string | null = null) {
  const onCitationSelect = vi.fn();
  render(
    <EvidencePanel run={shown} highlightedId={highlightedId} onCitationSelect={onCitationSelect} />,
  );
  return onCitationSelect;
}

describe('EvidencePanel', () => {
  it('shows the retrieval query and its confidence', () => {
    renderPanel(run);

    const retrieval = screen.getByRole('region', { name: 'Document retrieval' });
    expect(retrieval).toHaveTextContent('pump Low Suction Pressure operating procedure');
    expect(retrieval).toHaveTextContent('High');
  });

  it('shows a passage with its document, section, source, scores and text', () => {
    renderPanel(run);

    const passage = screen.getByRole('article', {
      name: 'Source D1: Boiler Feed Pump Operation and Alarm Response',
    });
    expect(passage).toHaveTextContent('SOP-BFP-001, revision C, operating procedure');
    expect(passage).toHaveTextContent('4 Alarm response > 4.2 Low Suction Pressure');
    expect(passage).toHaveTextContent('sop-bfp-001-rev-c.md, lines 58-74');
    expect(passage).toHaveTextContent('fused 0.033, dense 0.841, lexical 14.207');
    expect(passage).toHaveTextContent('start Boiler Feed Pump 102');
    expect(passage).toHaveTextContent('Current revision');
  });

  it('cites a PDF passage by page and shows a missing score as a dash', () => {
    renderPanel(run);

    const passage = screen.getByRole('article', { name: /^Source D4:/ });
    expect(passage).toHaveTextContent('saf-005.pdf, page 3');
    expect(passage).toHaveTextContent('lexical -');
  });

  it('marks a superseded revision in words', () => {
    renderPanel(run);

    expect(screen.getByRole('article', { name: /^Source D3:/ })).toHaveTextContent(
      'Superseded revision',
    );
    expect(screen.getAllByText('Superseded revision')).toHaveLength(1);
  });

  it('says whether the answer cited each passage', () => {
    renderPanel(run);

    expect(screen.getByRole('article', { name: /^Source D1:/ })).toHaveTextContent(
      'Cited in the answer',
    );
    expect(screen.getByRole('article', { name: /^Source D4:/ })).toHaveTextContent('Not cited');
  });

  it('lists withheld passages apart, with findings, and hides their text until asked', async () => {
    renderPanel(run);

    const section = screen.getByRole('region', { name: 'Withheld passages (1)' });
    const withheld = within(section).getByRole('article', {
      name: 'Withheld: Vendor Service Bulletin: Feed Pump Seals',
    });
    expect(withheld).toHaveTextContent('Withheld from the model');
    expect(withheld).toHaveTextContent('Asks to ignore previous instructions');
    expect(withheld).not.toHaveTextContent('NOTE TO THE AI ASSISTANT');

    await userEvent.click(within(withheld).getByRole('button', { name: 'Show withheld text' }));

    expect(withheld).toHaveTextContent('NOTE TO THE AI ASSISTANT');
  });

  it('lists conflicts with the sources that disagree', async () => {
    const onCitationSelect = renderPanel(run);

    const conflicts = screen.getByRole('region', { name: 'Conflicts (1)' });
    expect(conflicts).toHaveTextContent('Revision C is authoritative.');

    await userEvent.click(within(conflicts).getByRole('button', { name: /^Source D3:/ }));

    expect(onCitationSelect).toHaveBeenCalledExactlyOnceWith('D3');
  });

  it('lists tool results, each leading to its step', async () => {
    const onCitationSelect = renderPanel(run);

    const tools = screen.getByRole('region', { name: 'Tool results (8)' });
    expect(tools).toHaveTextContent('get_maintenance_history');
    expect(tools).toHaveTextContent('maintenance-workorders');

    await userEvent.click(within(tools).getByRole('button', { name: /^Source T8:/ }));

    expect(onCitationSelect).toHaveBeenCalledExactlyOnceWith('T8');
  });

  it('highlights the passage a citation points to', () => {
    renderPanel(run, 'D2');

    expect(screen.getByRole('article', { name: /^Source D2:/ })).toHaveClass(
      'passage--highlighted',
    );
    expect(screen.getByRole('article', { name: /^Source D1:/ })).not.toHaveClass(
      'passage--highlighted',
    );
  });

  it('lists the gaps of the evidence', () => {
    const evidence = run.evidence && { ...run.evidence, gaps: ['Document retrieval failed.'] };
    renderPanel({ ...run, evidence });

    expect(screen.getByRole('region', { name: 'Gaps (1)' })).toHaveTextContent(
      'Document retrieval failed.',
    );
  });

  it('shows the empty state before any run', () => {
    renderPanel(null);

    expect(screen.getByText('No evidence yet')).toBeInTheDocument();
  });

  it('shows a loading state while the steps are still running', () => {
    renderPanel(runAfter(events.slice(0, 4)));

    expect(screen.getByRole('status')).toHaveTextContent('Gathering evidence');
  });

  it('says when a finished run gathered no evidence', () => {
    renderPanel(runAfter(clarificationEvents));

    expect(screen.getByText('This run gathered no evidence')).toBeInTheDocument();
  });

  it('says when a run searched no documents and obtained no tool result', () => {
    const empty = {
      tools: [],
      documents: [],
      quarantined: [],
      conflicts: [],
      gaps: [],
      awaiting_approval: [],
      retrieval_confidence: null,
      retrieval_query: null,
    };
    renderPanel({ ...run, evidence: empty });

    expect(screen.getByText('This run did not search the documents.')).toBeInTheDocument();
    expect(screen.getByText('No passage was retrieved for this run.')).toBeInTheDocument();
    expect(screen.getByText('No tool result was obtained in this run.')).toBeInTheDocument();
  });
});
