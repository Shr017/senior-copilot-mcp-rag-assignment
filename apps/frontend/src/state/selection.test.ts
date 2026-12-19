import { describe, expect, it } from 'vitest';
import { resolveCitation } from '../lib/citations';
import * as acceptance from '../test/fixtures/acceptanceRun';
import { RUN_ID } from '../test/fixtures/builders';
import { recallEvents, RECALL_RUN_ID } from '../test/fixtures/scenarios';
import { stateAfter } from '../test/helpers';
import { INITIAL_STATE } from './runState';
import {
  NO_SELECTION,
  selectCitation,
  selectedRun,
  selectRun,
  selectStep,
  type Selection,
} from './selection';

function target(citationId: string) {
  const resolved = resolveCitation(acceptance.evidence, citationId);
  if (resolved === null) {
    throw new Error(`The fixture has no evidence ${citationId}`);
  }
  return resolved;
}

describe('selectedRun', () => {
  const state = stateAfter(recallEvents, stateAfter(acceptance.events));

  it('follows the newest run until one is chosen', () => {
    expect(selectedRun(INITIAL_STATE, NO_SELECTION)).toBeNull();
    expect(selectedRun(state, NO_SELECTION)?.runId).toBe(RECALL_RUN_ID);
    expect(selectedRun(state, selectRun(RUN_ID))?.runId).toBe(RUN_ID);
  });

  it('returns nothing for a run that does not exist', () => {
    expect(selectedRun(state, selectRun('run-unknown'))).toBeNull();
  });
});

describe('selectCitation', () => {
  it('selects the step behind a tool citation and asks to reveal it', () => {
    expect(selectCitation(NO_SELECTION, RUN_ID, target('T3'))).toEqual({
      runId: RUN_ID,
      stepId: 'summary',
      evidenceId: null,
      reveal: { elementId: 'step-summary' },
    });
  });

  it('highlights the passage behind a document citation and asks to reveal it', () => {
    expect(selectCitation(NO_SELECTION, RUN_ID, target('D2'))).toEqual({
      runId: RUN_ID,
      stepId: null,
      evidenceId: 'D2',
      reveal: { elementId: 'evidence-D2' },
    });
  });

  it('creates a new request for every click, so the same source is revealed again', () => {
    const first = selectCitation(NO_SELECTION, RUN_ID, target('D2'));
    const second = selectCitation(first, RUN_ID, target('D2'));

    expect(second.reveal).toEqual(first.reveal);
    expect(second.reveal).not.toBe(first.reveal);
  });

  it('keeps the other selection within a run and drops it across runs', () => {
    const inRun: Selection = { ...selectRun(RUN_ID), stepId: 'asset', evidenceId: 'D1' };

    expect(selectCitation(inRun, RUN_ID, target('T3'))).toMatchObject({ evidenceId: 'D1' });
    expect(selectCitation(inRun, RUN_ID, target('D2'))).toMatchObject({ stepId: 'asset' });
    expect(selectCitation(inRun, 'run-other', target('T3'))).toMatchObject({ evidenceId: null });
    expect(selectCitation(inRun, 'run-other', target('D2'))).toMatchObject({ stepId: null });
  });
});

describe('selectStep', () => {
  it('opens the step without asking for another reveal', () => {
    const cited = selectCitation(NO_SELECTION, RUN_ID, target('D2'));

    const next = selectStep(cited, RUN_ID, 'trend');

    expect(next).toEqual({ ...cited, stepId: 'trend' });
    expect(next.reveal).toBe(cited.reveal);
  });

  it('drops the highlighted passage of another run', () => {
    const cited = selectCitation(NO_SELECTION, RUN_ID, target('D2'));

    expect(selectStep(cited, 'run-other', 'asset').evidenceId).toBeNull();
  });
});
