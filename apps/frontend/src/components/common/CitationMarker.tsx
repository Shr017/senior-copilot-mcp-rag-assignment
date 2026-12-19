// The marker of one cited source, such as T1 or D2. Activating it takes the
// reader to the evidence: the step for a tool result, the passage for a
// document.

import { describeCitation, type CitationTarget } from '../../lib/citations';
import './CitationMarker.css';

interface CitationMarkerProps {
  citationId: string;
  /** The evidence the identifier resolves to, or null when there is none. */
  target: CitationTarget | null;
  onSelect: (citationId: string) => void;
}

export function CitationMarker({ citationId, target, onSelect }: CitationMarkerProps) {
  if (target === null) {
    return (
      <span className="citation citation--unresolved" title="This source is not in the evidence">
        {citationId}
      </span>
    );
  }
  const description = describeCitation(target);
  return (
    <button
      type="button"
      className={`citation citation--${target.kind}`}
      title={description}
      aria-label={`Source ${citationId}: ${description}`}
      onClick={() => onSelect(citationId)}
    >
      {citationId}
    </button>
  );
}
