// The plan as a graph: one column per dependency depth, an edge from every
// step to the steps that need its result. Edges are drawn in SVG behind the
// nodes; the nodes themselves are an ordered list of buttons.

import { layoutGraph, NODE_HEIGHT, NODE_WIDTH } from '../../lib/graphLayout';
import type { StepView } from '../../state/runState';
import { GraphNodeButton } from './GraphNodeButton';
import './ExecutionGraph.css';

interface ExecutionGraphProps {
  steps: StepView[];
  selectedStepId: string | null;
  onStepSelect: (stepId: string) => void;
}

export function ExecutionGraph({ steps, selectedStepId, onStepSelect }: ExecutionGraphProps) {
  const layout = layoutGraph(
    steps.map((view) => ({ id: view.step.step_id, depends_on: view.step.depends_on })),
  );
  const views = new Map(steps.map((view) => [view.step.step_id, view]));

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
            const active = edge.from === selectedStepId || edge.to === selectedStepId;
            return (
              <path
                key={`${edge.from}-${edge.to}`}
                className={active ? 'graph__edge graph__edge--active' : 'graph__edge'}
                d={edge.path}
              />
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
                className="graph__node"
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
