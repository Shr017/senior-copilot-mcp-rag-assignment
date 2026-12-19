// The tool results the answer may cite. Each entry leads to its step in the
// execution view, where the arguments and the full output are shown.

import type { ToolEvidence } from '../../api/types';
import { CitationMarker } from '../common/CitationMarker';
import { ServerTag } from '../common/ServerTag';

interface ToolEvidenceListProps {
  tools: ToolEvidence[];
  cited: ReadonlySet<string>;
  onCitationSelect: (citationId: string) => void;
}

export function ToolEvidenceList({ tools, cited, onCitationSelect }: ToolEvidenceListProps) {
  return (
    <ul className="tool-evidence">
      {tools.map((item) => (
        <li key={item.id} className="tool-evidence__item">
          <CitationMarker
            citationId={item.id}
            target={{ kind: 'tool', evidence: item }}
            onSelect={onCitationSelect}
          />
          <span className="tool-evidence__body">
            <span className="tool-evidence__call">
              <code>{item.tool}</code>
              <ServerTag server={item.server} />
            </span>
            <span className="muted small">
              {item.purpose}. {cited.has(item.id) ? 'Cited in the answer.' : 'Not cited.'}
            </span>
          </span>
        </li>
      ))}
    </ul>
  );
}
