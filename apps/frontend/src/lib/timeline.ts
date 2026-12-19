// Layout of the execution timeline: where the bar of each step starts and
// how wide it is, as percentages of the period the run's steps cover.

import type { StepRun } from '../api/types';

const MIN_BAR_PERCENT = 1;
const FULL = 100;

export interface TimelineBar {
  offsetPercent: number;
  widthPercent: number;
}

export interface TimelineRow {
  stepId: string;
  /** Null for a step that never started, such as a skipped one. */
  bar: TimelineBar | null;
}

export interface TimelineLayout {
  rows: TimelineRow[];
  /** Length of the covered period in milliseconds. */
  totalMs: number;
}

interface Interval {
  start: number;
  end: number;
}

function intervalOf(step: StepRun, now: number): Interval | null {
  if (step.started_at === null) {
    return null;
  }
  const start = Date.parse(step.started_at);
  const end = step.finished_at === null ? now : Date.parse(step.finished_at);
  return { start, end: Math.max(start, end) };
}

/**
 * Lay out the steps of a run on a common time axis.
 *
 * `lastEventAt` is the time of the newest event of the run. A step that is
 * still running has no end yet, so its bar is drawn up to that moment.
 */
export function layoutTimeline(steps: readonly StepRun[], lastEventAt: string): TimelineLayout {
  const now = Date.parse(lastEventAt);
  const intervals = steps.map((step) => intervalOf(step, now));
  const known = intervals.filter((interval) => interval !== null);
  if (known.length === 0) {
    return { rows: steps.map((step) => ({ stepId: step.step_id, bar: null })), totalMs: 0 };
  }
  const origin = Math.min(...known.map((interval) => interval.start));
  const totalMs = Math.max(...known.map((interval) => interval.end)) - origin;

  const rows = steps.map((step, index): TimelineRow => {
    const interval = intervals[index] ?? null;
    if (interval === null) {
      return { stepId: step.step_id, bar: null };
    }
    if (totalMs === 0) {
      return { stepId: step.step_id, bar: { offsetPercent: 0, widthPercent: FULL } };
    }
    const widthPercent = Math.max(
      MIN_BAR_PERCENT,
      ((interval.end - interval.start) / totalMs) * FULL,
    );
    const offsetPercent = Math.min(
      ((interval.start - origin) / totalMs) * FULL,
      FULL - widthPercent,
    );
    return { stepId: step.step_id, bar: { offsetPercent, widthPercent } };
  });
  return { rows, totalMs };
}
