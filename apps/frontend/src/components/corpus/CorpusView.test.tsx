import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { documentSummaries } from '../../test/fixtures/catalog';
import { jsonResponse, stubBackend } from '../../test/helpers';
import { CorpusView } from './CorpusView';

describe('CorpusView', () => {
  it('lists the indexed documents with their metadata', async () => {
    stubBackend({ 'GET /api/rag/documents': () => jsonResponse({ documents: documentSummaries }) });
    render(<CorpusView />);

    expect(screen.getByRole('status')).toHaveTextContent('Loading documents');

    const table = await screen.findByRole('table', { name: '3 indexed document revisions' });
    const rows = within(table).getAllByRole('row').slice(1);
    expect(rows).toHaveLength(3);
    expect(rows[0]).toHaveTextContent('SOP-BFP-001');
    expect(rows[0]).toHaveTextContent('Boiler Feed Pump Operation and Alarm Response');
    expect(rows[0]).toHaveTextContent('sop-bfp-001-rev-c.md');
    expect(rows[0]).toHaveTextContent('Operating procedure');
    expect(rows[0]).toHaveTextContent('C, effective 2026-03-16');
    expect(rows[0]).toHaveTextContent('Supersedes SOP-BFP-001 rev B');
    expect(rows[0]).toHaveTextContent('BFP-101, BFP-102');
    expect(rows[0]).toHaveTextContent('Unit 1 Operations Superintendent');
    expect(rows[0]).toHaveTextContent('14 chunks');
  });

  it('marks superseded revisions and documents with withheld chunks', async () => {
    stubBackend({ 'GET /api/rag/documents': () => jsonResponse({ documents: documentSummaries }) });
    render(<CorpusView />);

    const rows = (await screen.findAllByRole('row')).slice(1);

    expect(rows[0]).toHaveTextContent('Current');
    expect(rows[1]).toHaveTextContent('Superseded');
    expect(rows[2]).toHaveTextContent('1 withheld');
    expect(rows[0]).not.toHaveTextContent('withheld');
  });

  it('shows the empty state', async () => {
    stubBackend({ 'GET /api/rag/documents': () => jsonResponse({ documents: [] }) });
    render(<CorpusView />);

    expect(await screen.findByText('The index holds no documents')).toBeInTheDocument();
  });

  it('shows the error state and loads again on retry', async () => {
    let attempts = 0;
    stubBackend({
      'GET /api/rag/documents': () => {
        attempts += 1;
        return attempts === 1
          ? jsonResponse({ error: { code: 'INTERNAL', message: 'The index is not ready.' } }, 500)
          : jsonResponse({ documents: documentSummaries });
      },
    });
    render(<CorpusView />);

    expect(await screen.findByRole('alert')).toHaveTextContent('The index is not ready.');
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));

    expect(await screen.findByRole('table')).toBeInTheDocument();
  });
});
