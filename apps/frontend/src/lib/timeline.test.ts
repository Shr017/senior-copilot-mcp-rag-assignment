import { describe, expect, it } from 'vitest';
import { steps } from '../test/fixtures/acceptanceRun';
import { at } from '../test/fixtures/builders';
import { skippedStep } from '../test/fixtures/scenarios';
import { layoutTimeline } from './timeline';

describe('layoutTimeline', () => {
  it('covers the period from the first start to the last finish', () => {
    const layout = layoutTimeline(steps, at(2000));

    expect(layout.totalMs).toBe(802);
    expect(layout.rows.map((row) => row.stepId)).toEqual(steps.map((step) => step.step_id));
  });

  it('positions each bar by the start and the duration of its step', () => {
    const layout = layoutTimeline(steps, at(2000));
    const asset = layout.rows[0]?.bar;
    const correlation = layout.rows[4]?.bar;

    expect(asset?.offsetPercent).toBe(0);
    expect(asset?.widthPercent).toBeCloseTo((142 / 802) * 100);
    expect(correlation?.offsetPercent).toBeCloseTo((160 / 802) * 100);
    expect(correlation?.widthPercent).toBeCloseTo((642 / 802) * 100);
  });

  it('draws a running step up to the newest event', () => {
    const [first, second] = steps;
    if (first === undefined || second === undefined) {
      throw new Error('The fixture is too short');
    }
    const running = { ...second, status: 'running', finished_at: null } as const;

    const layout = layoutTimeline([first, running], at(1100));

    expect(layout.totalMs).toBe(1000);
    expect(layout.rows[1]?.bar).toEqual({ offsetPercent: 15, widthPercent: 85 });
  });

  it('has no bar for a step that never started', () => {
    const layout = layoutTimeline([...steps, skippedStep], at(2000));

    expect(layout.rows.at(-1)).toEqual({ stepId: 'recommendations', bar: null });
  });

  it('keeps a very short step visible and inside the track', () => {
    const [first, second] = steps;
    if (first === undefined || second === undefined) {
      throw new Error('The fixture is too short');
    }
    const long = { ...first, started_at: at(0), finished_at: at(100_000) };
    const brief = { ...second, started_at: at(99_999), finished_at: at(100_000) };

    const bar = layoutTimeline([long, brief], at(100_000)).rows[1]?.bar;

    expect(bar).toEqual({ offsetPercent: 99, widthPercent: 1 });
  });

  it('fills the track when all steps took no measurable time', () => {
    const [first] = steps;
    if (first === undefined) {
      throw new Error('The fixture is too short');
    }
    const instant = { ...first, started_at: at(5), finished_at: at(5) };

    expect(layoutTimeline([instant], at(5))).toEqual({
      rows: [{ stepId: 'asset', bar: { offsetPercent: 0, widthPercent: 100 } }],
      totalMs: 0,
    });
  });

  it('returns rows without bars when no step has started', () => {
    expect(layoutTimeline([skippedStep], at(0))).toEqual({
      rows: [{ stepId: 'recommendations', bar: null }],
      totalMs: 0,
    });
  });
});
