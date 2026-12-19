// Shows a JSON value as a tree of text nodes. Backend data is never
// interpreted as markup: every value is rendered as text.

import { JsonNode } from './JsonNode';
import './JsonView.css';

interface JsonViewProps {
  value: unknown;
  /** Names the tree for assistive tools, for example "Output of step asset". */
  label: string;
}

export function JsonView({ value, label }: JsonViewProps) {
  return (
    <div className="json" role="group" aria-label={label}>
      <JsonNode value={value} depth={0} />
    </div>
  );
}
