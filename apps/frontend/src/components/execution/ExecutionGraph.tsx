// The plan as a graph: one node per step, laid out in columns by dependency
// depth, with an edge for every dependency. An edge takes the colour of the
// state of the step it leads to, and moves while that step is running, so
// the progress of a run can be followed along the lines. Selecting a node
// shows the detail of the step below the graph.

import type { StepStatus } from '../../api/types';
import { layoutGraph, NODE_HEIGHT, NODE_WIDTH, type GraphNode } from '../../lib/graphLayout';
import { STEP_STATUS } from '../../lib/stepStatus';
import type { StepView } from '../../state/runState';
import { GraphNodeButton } from './GraphNodeButton';
import './ExecutionGraph.css';

interface ExecutionGraphProps {
  steps: StepView[];
  selectedStepId: string | null;
  onStepSelect: (stepId: string) => void;
}

/** Radius of the dot that ends an edge at the side of a node. */
const PORT_RADIUS = 3.5;

/** Nodes appear column by column; columns beyond this one appear with it. */
const MAX_STAGGER = 4;

/** The states in which the executor is working on a step. */
const IN_FLIGHT: ReadonlySet<StepStatus> = new Set(['running', 'retrying']);

/** The states in which nothing has passed along the edge into a step. */
const NOT_REACHED: ReadonlySet<StepStatus> = new Set(['pending', 'skipped']);

function edgeClassName(target: StepStatus, selected: boolean): string {
  const names = ['graph__link', `tone-${STEP_STATUS[target].tone}`];
  if (IN_FLIGHT.has(target)) {
    names.push('graph__link--flowing');
  }
  if (NOT_REACHED.has(target)) {
    names.push('graph__link--idle');
  }
  if (selected) {
    names.push('graph__link--active');
  }
  return names.join(' ');
}

export function ExecutionGraph({ steps, selectedStepId, onStepSelect }: ExecutionGraphProps) {
  const layout = layoutGraph(
    steps.map((view) => ({ id: view.step.step_id, depends_on: view.step.depends_on })),
  );
  const views = new Map(steps.map((view) => [view.step.step_id, view]));
  const positions = new Map<string, GraphNode>(layout.nodes.map((node) => [node.id, node]));

  return (
    <div className="graph" role="group" aria-label="Execution graph">
      <div className="graph__canvas" style={{ width: layout.width, height: layout.height }}>
        <svg
          className="graph__edges"
          width={layout.width}
          height={layout.height}
          aria-hidden="true"
          focusable="false"
        >
          {layout.edges.map((edge) => {
            const from = positions.get(edge.from);
            const to = positions.get(edge.to);
            const target = views.get(edge.to);
            if (from === undefined || to === undefined || target === undefined) {
              return null;
            }
            const selected = edge.from === selectedStepId || edge.to === selectedStepId;
            return (
              <g
                key={`${edge.from}-${edge.to}`}
                className={edgeClassName(target.step.status, selected)}
                data-from={edge.from}
                data-to={edge.to}
              >
                <path className="graph__edge" d={edge.path} />
                <circle
                  className="graph__port"
                  cx={from.x + NODE_WIDTH}
                  cy={from.y + NODE_HEIGHT / 2}
                  r={PORT_RADIUS}
                />
                <circle
                  className="graph__port"
                  cx={to.x}
                  cy={to.y + NODE_HEIGHT / 2}
                  r={PORT_RADIUS}
                />
              </g>
            );
          })}
        </svg>
        <ol className="graph__nodes">
          {layout.nodes.map((node) => {
            const view = views.get(node.id);
            if (view === undefined) {
              return null;
            }
            return (
              <li
                key={node.id}
                className={`graph__node graph__node--column-${Math.min(node.depth, MAX_STAGGER)}`}
                style={{ left: node.x, top: node.y, width: NODE_WIDTH, height: NODE_HEIGHT }}
              >
                <GraphNodeButton
                  view={view}
                  selected={node.id === selectedStepId}
                  onSelect={onStepSelect}
                />
              </li>
            );
          })}
        </ol>
      </div>
    </div>
  );
}
