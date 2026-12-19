import { describe, expect, it } from 'vitest';
import { plan } from '../test/fixtures/acceptanceRun';
import {
  COLUMN_GAP,
  layoutGraph,
  NODE_HEIGHT,
  NODE_WIDTH,
  PADDING,
  ROW_GAP,
  type GraphLayout,
} from './graphLayout';

function depths(layout: GraphLayout): Record<string, number> {
  return Object.fromEntries(layout.nodes.map((node) => [node.id, node.depth]));
}

describe('layoutGraph', () => {
  const layout = layoutGraph(plan.steps);

  it('places each step one column after its deepest dependency', () => {
    expect(depths(layout)).toEqual({
      asset: 0,
      metadata: 1,
      summary: 1,
      trend: 1,
      correlation: 1,
      latest: 1,
      maintenance: 1,
      recommendations: 2,
      documents: 2,
    });
  });

  it('stacks the steps of a column in plan order', () => {
    const column = layout.nodes.filter((node) => node.depth === 1);

    expect(column.map((node) => node.id)).toEqual([
      'metadata',
      'summary',
      'trend',
      'correlation',
      'latest',
      'maintenance',
    ]);
    expect(column.map((node) => node.row)).toEqual([0, 1, 2, 3, 4, 5]);
    expect(column[1]).toMatchObject({
      x: PADDING + NODE_WIDTH + COLUMN_GAP,
      y: PADDING + NODE_HEIGHT + ROW_GAP,
    });
  });

  it('draws one edge per dependency', () => {
    const pairs = layout.edges.map((edge) => `${edge.from}>${edge.to}`);

    expect(pairs).toHaveLength(9);
    expect(pairs).toContain('asset>summary');
    expect(pairs).toContain('latest>recommendations');
    expect(pairs).toContain('asset>documents');
    expect(pairs).toContain('summary>documents');
  });

  it('runs each edge from the right side of its source to the left side of its target', () => {
    const edge = layout.edges.find((candidate) => candidate.to === 'metadata');
    const startX = PADDING + NODE_WIDTH;
    const endX = PADDING + NODE_WIDTH + COLUMN_GAP;
    const middleY = PADDING + NODE_HEIGHT / 2;

    expect(edge?.path).toBe(
      `M ${startX} ${middleY} C ${(startX + endX) / 2} ${middleY}, ` +
        `${(startX + endX) / 2} ${middleY}, ${endX} ${middleY}`,
    );
  });

  it('sizes the canvas to its columns and its tallest column', () => {
    expect(layout.width).toBe(2 * PADDING + 3 * NODE_WIDTH + 2 * COLUMN_GAP);
    expect(layout.height).toBe(2 * PADDING + 6 * NODE_HEIGHT + 5 * ROW_GAP);
  });

  it('returns an empty layout for a plan without steps', () => {
    expect(layoutGraph([])).toEqual({ nodes: [], edges: [], width: 0, height: 0 });
  });

  it('ignores a dependency that is not an earlier step', () => {
    const malformed = layoutGraph([
      { id: 'a', depends_on: ['missing', 'b'] },
      { id: 'b', depends_on: ['a'] },
    ]);

    expect(depths(malformed)).toEqual({ a: 0, b: 1 });
    expect(malformed.edges.map((edge) => `${edge.from}>${edge.to}`)).toEqual(['a>b']);
  });
});
