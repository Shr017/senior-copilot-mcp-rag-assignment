// One statement of the answer with the sources it cites. A statement that no
// evidence supports is marked as such, in words.

import type { EvidenceBundle, Statement } from '../../api/types';
import { resolveCitation } from '../../lib/citations';
import { Badge } from '../common/Badge';
import { CitationMarker } from '../common/CitationMarker';

interface StatementViewProps {
  statement: Statement;
  evidence: EvidenceBundle | null;
  onCitationSelect: (citationId: string) => void;
}

export function StatementView({ statement, evidence, onCitationSelect }: StatementViewProps) {
  return (
    <span className={statement.supported ? 'statement' : 'statement statement--unsupported'}>
      <span className="statement__text">{statement.text}</span>
      {statement.citations.length > 0 && (
        <span className="statement__citations">
          {statement.citations.map((citationId) => (
            <CitationMarker
              key={citationId}
              citationId={citationId}
              target={resolveCitation(evidence, citationId)}
              onSelect={onCitationSelect}
            />
          ))}
        </span>
      )}
      {!statement.supported && (
        <Badge tone="warning" icon="alert">
          Unsupported by evidence
        </Badge>
      )}
    </span>
  );
}
