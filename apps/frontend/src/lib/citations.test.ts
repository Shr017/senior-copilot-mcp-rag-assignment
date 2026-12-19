import { describe, expect, it } from 'vitest';
import { answer, evidence } from '../test/fixtures/acceptanceRun';
import {
  answerStatements,
  citedEvidenceIds,
  describeCitation,
  describeSourcePosition,
  resolveCitation,
} from './citations';

function documentById(evidenceId: string) {
  const target = resolveCitation(evidence, evidenceId);
  if (target?.kind !== 'document') {
    throw new Error(`The fixture has no document ${evidenceId}`);
  }
  return target.evidence;
}

describe('resolveCitation', () => {
  it('resolves a tool identifier to the tool evidence and its step', () => {
    const target = resolveCitation(evidence, 'T8');

    expect(target).toMatchObject({
      kind: 'tool',
      evidence: {
        step_id: 'maintenance',
        server: 'maintenance-workorders',
        tool: 'get_maintenance_history',
      },
    });
  });

  it('resolves a document identifier to the retrieved passage', () => {
    expect(resolveCitation(evidence, 'D3')).toMatchObject({
      kind: 'document',
      evidence: { doc_id: 'SOP-BFP-001', revision: 'B', status: 'superseded' },
    });
  });

  it('returns null for an identifier that is not citable', () => {
    expect(resolveCitation(evidence, 'D9')).toBeNull();
    expect(resolveCitation(evidence, 'Q1')).toBeNull();
    expect(resolveCitation(null, 'T1')).toBeNull();
  });
});

describe('describeCitation', () => {
  it('names the server and tool of a tool result', () => {
    const target = resolveCitation(evidence, 'T3');

    expect(target && describeCitation(target)).toBe('alarm-management.get_alarm_summary');
  });

  it('gives the full reference of a passage', () => {
    const target = resolveCitation(evidence, 'D2');

    expect(target && describeCitation(target)).toBe(
      'TSG-PUMP-002 rev A, section "3.1 Cavitation" (tsg-pump-002.md, lines 31-44)',
    );
  });
});

describe('citedEvidenceIds', () => {
  it('collects the citations of every statement of the answer', () => {
    expect([...citedEvidenceIds(answer)].sort()).toEqual([
      'D1',
      'D2',
      'D3',
      'T3',
      'T4',
      'T5',
      'T7',
      'T8',
    ]);
  });

  it('is empty when there is no answer', () => {
    expect(citedEvidenceIds(null).size).toBe(0);
  });

  it('reads the statements in the order the answer presents them', () => {
    const statements = answerStatements(answer);

    expect(statements[0]).toBe(answer.summary);
    expect(statements.at(-1)).toBe(answer.conflicts[0]);
    expect(statements).toHaveLength(9);
  });
});

describe('describeSourcePosition', () => {
  it('cites a line range, a single line, or a page', () => {
    const passage = documentById('D1');

    expect(describeSourcePosition(passage)).toBe('lines 58-74');
    expect(describeSourcePosition({ ...passage, end_line: 58 })).toBe('line 58');
    expect(describeSourcePosition(documentById('D4'))).toBe('page 3');
  });

  it('says so when the position was not recorded', () => {
    const passage = { ...documentById('D1'), start_line: null, end_line: null };

    expect(describeSourcePosition(passage)).toBe('position not recorded');
  });
});
