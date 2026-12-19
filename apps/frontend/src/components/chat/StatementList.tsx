// A titled section of the answer that lists statements. Nothing is rendered
// for a section without statements.

import type { EvidenceBundle, Statement } from '../../api/types';
import { StatementView } from './StatementView';

interface StatementListProps {
  title: string;
  statements: Statement[];
  /** Numbered when the order matters, as for recommended actions. */
  ordered?: boolean;
  evidence: EvidenceBundle | null;
  onCitationSelect: (citationId: string) => void;
}

export function StatementList({
  title,
  statements,
  ordered = false,
  evidence,
  onCitationSelect,
}: StatementListProps) {
  if (statements.length === 0) {
    return null;
  }
  const List = ordered ? 'ol' : 'ul';
  return (
    <section className="answer__section">
      <h4>{title}</h4>
      <List className={ordered ? 'answer__list answer__list--ordered' : 'answer__list'}>
        {statements.map((statement, index) => (
          <li key={index}>
            <StatementView
              statement={statement}
              evidence={evidence}
              onCitationSelect={onCitationSelect}
            />
          </li>
        ))}
      </List>
    </section>
  );
}
