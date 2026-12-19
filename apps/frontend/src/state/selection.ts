// What the user is looking at: the run shown in the execution and evidence
// regions, the step opened there, and the document passage highlighted by a
// citation. Kept apart from the run state because it is purely presentational.

import type { CitationTarget } from '../lib/citations';
import { evidenceElementId, stepElementId } from '../lib/elementIds';
import type { CopilotState, RunView } from './runState';

/** Asks for one element to be scrolled into view and focused. */
export interface RevealRequest {
  elementId: string;
}

export interface Selection {
  /** Null follows the newest run of the conversation. */
  runId: string | null;
  stepId: string | null;
  evidenceId: string | null;
  /** Set by following a citation; a new object for every click. */
  reveal: RevealRequest | null;
}

export const NO_SELECTION: Selection = {
  runId: null,
  stepId: null,
  evidenceId: null,
  reveal: null,
};

function latestRunId(state: CopilotState): string | null {
  for (let index = state.turns.length - 1; index >= 0; index -= 1) {
    const runId = state.turns[index]?.runId ?? null;
    if (runId !== null) {
      return runId;
    }
  }
  return null;
}

/** Return the run the execution and evidence regions show. */
export function selectedRun(state: CopilotState, selection: Selection): RunView | null {
  const runId = selection.runId ?? latestRunId(state);
  return runId === null ? null : (state.runs[runId] ?? null);
}

export function selectRun(runId: string): Selection {
  return { ...NO_SELECTION, runId };
}

/** Open a step that the user picked in the graph or the timeline. */
export function selectStep(selection: Selection, runId: string, stepId: string): Selection {
  return {
    runId,
    stepId,
    evidenceId: selection.runId === runId ? selection.evidenceId : null,
    reveal: selection.reveal,
  };
}

/**
 * Select what a citation points to: the step that produced a tool result, or
 * the retrieved passage of a document. The target is also revealed.
 */
export function selectCitation(
  selection: Selection,
  runId: string,
  target: CitationTarget,
): Selection {
  const sameRun = selection.runId === runId;
  if (target.kind === 'tool') {
    const stepId = target.evidence.step_id;
    return {
      runId,
      stepId,
      evidenceId: sameRun ? selection.evidenceId : null,
      reveal: { elementId: stepElementId(stepId) },
    };
  }
  return {
    runId,
    stepId: sameRun ? selection.stepId : null,
    evidenceId: target.evidence.id,
    reveal: { elementId: evidenceElementId(target.evidence.id) },
  };
}
