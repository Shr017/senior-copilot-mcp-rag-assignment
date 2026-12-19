// A sketch of an execution graph, shown before the first run so that the
// panel says what will appear in it. It is decoration: the notice beside it
// carries the meaning.

const NODE_WIDTH = 132;
const NODE_HEIGHT = 56;

/** Top-left corners of the sketched steps, in two columns and a final one. */
const NODES = [
  { x: 12, y: 12 },
  { x: 12, y: 92 },
  { x: 12, y: 172 },
  { x: 194, y: 52 },
  { x: 194, y: 132 },
  { x: 376, y: 92 },
] as const;

/** Pairs of indices into NODES: an edge from the first to the second. */
const EDGES = [
  [0, 3],
  [1, 3],
  [1, 4],
  [2, 4],
  [3, 5],
  [4, 5],
] as const;

function edgePath(fromIndex: number, toIndex: number): string {
  const from = NODES[fromIndex];
  const to = NODES[toIndex];
  if (from === undefined || to === undefined) {
    return '';
  }
  const startX = from.x + NODE_WIDTH;
  const startY = from.y + NODE_HEIGHT / 2;
  const endY = to.y + NODE_HEIGHT / 2;
  const middleX = (startX + to.x) / 2;
  return `M ${startX} ${startY} C ${middleX} ${startY}, ${middleX} ${endY}, ${to.x} ${endY}`;
}

export function EmptyGraph() {
  return (
    <svg
      className="empty-graph"
      viewBox="0 0 520 240"
      preserveAspectRatio="xMidYMid meet"
      aria-hidden="true"
      focusable="false"
    >
      {EDGES.map(([from, to]) => (
        <path key={`${from}-${to}`} className="empty-graph__edge" d={edgePath(from, to)} />
      ))}
      {NODES.map((node, index) => (
        <g key={index} className="empty-graph__node">
          <rect x={node.x} y={node.y} width={NODE_WIDTH} height={NODE_HEIGHT} rx="9" />
          <circle cx={node.x + 16} cy={node.y + 18} r="4.5" />
          <line x1={node.x + 28} y1={node.y + 18} x2={node.x + 84} y2={node.y + 18} />
          <line x1={node.x + 12} y1={node.y + 38} x2={node.x + 112} y2={node.y + 38} />
        </g>
      ))}
    </svg>
  );
}
