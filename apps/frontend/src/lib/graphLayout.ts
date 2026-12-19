// Layout of the execution graph. A step is placed in the column given by its
// dependency depth: a step without dependencies has depth 0, and every other
// step lies one column to the right of its deepest dependency.

export const NODE_WIDTH = 192;
export const NODE_HEIGHT = 128;
export const COLUMN_GAP = 32;
export const ROW_GAP = 12;
export const PADDING = 12;

export interface GraphStep {
  id: string;
  depends_on: readonly string[];
}

export interface GraphNode {
  id: string;
  depth: number;
  row: number;
  x: number;
  y: number;
}

export interface GraphEdge {
  from: string;
  to: string;
  /** SVG path from the right edge of `from` to the left edge of `to`. */
  path: string;
}

export interface GraphLayout {
  nodes: GraphNode[];
  edges: GraphEdge[];
  width: number;
  height: number;
}

function edgePath(from: GraphNode, to: GraphNode): string {
  const startX = from.x + NODE_WIDTH;
  const startY = from.y + NODE_HEIGHT / 2;
  const endX = to.x;
  const endY = to.y + NODE_HEIGHT / 2;
  const middleX = (startX + endX) / 2;
  return `M ${startX} ${startY} C ${middleX} ${startY}, ${middleX} ${endY}, ${endX} ${endY}`;
}

/**
 * Compute positions and edges for the steps of a plan.
 *
 * Steps must be listed so that every step comes after the steps it depends
 * on, which the backend's plan validator guarantees. A dependency that is not
 * an earlier step is ignored, so a malformed plan still produces a layout.
 */
export function layoutGraph(steps: readonly GraphStep[]): GraphLayout {
  const placed = new Map<string, GraphNode>();
  const rowsInColumn: number[] = [];
  const edges: GraphEdge[] = [];

  for (const step of steps) {
    const dependencies: GraphNode[] = [];
    for (const dependencyId of step.depends_on) {
      const dependency = placed.get(dependencyId);
      if (dependency !== undefined) {
        dependencies.push(dependency);
      }
    }
    const depth =
      dependencies.length === 0 ? 0 : Math.max(...dependencies.map((node) => node.depth)) + 1;
    const row = rowsInColumn[depth] ?? 0;
    rowsInColumn[depth] = row + 1;

    const node: GraphNode = {
      id: step.id,
      depth,
      row,
      x: PADDING + depth * (NODE_WIDTH + COLUMN_GAP),
      y: PADDING + row * (NODE_HEIGHT + ROW_GAP),
    };
    placed.set(step.id, node);
    for (const dependency of dependencies) {
      edges.push({ from: dependency.id, to: node.id, path: edgePath(dependency, node) });
    }
  }

  const columns = rowsInColumn.length;
  const rows = Math.max(0, ...rowsInColumn);
  return {
    nodes: [...placed.values()],
    edges,
    width: columns === 0 ? 0 : 2 * PADDING + columns * NODE_WIDTH + (columns - 1) * COLUMN_GAP,
    height: rows === 0 ? 0 : 2 * PADDING + rows * NODE_HEIGHT + (rows - 1) * ROW_GAP,
  };
}
