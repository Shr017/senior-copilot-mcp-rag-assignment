// One retrieved passage that the answer was allowed to cite, with its
// source, scores and text. A superseded revision is marked as such.

import type { DocumentEvidence } from '../../api/types';
import { evidenceElementId } from '../../lib/elementIds';
import { capitalize } from '../../lib/format';
import { unwrapLines } from '../../lib/text';
import { Badge } from '../common/Badge';
import { PassageFields } from './PassageFields';

const SUPERSEDED = 'superseded';

interface PassageCardProps {
  passage: DocumentEvidence;
  /** True when at least one statement of the answer cites the passage. */
  cited: boolean;
  /** True when a citation that was just followed points here. */
  highlighted: boolean;
}

export function PassageCard({ passage, cited, highlighted }: PassageCardProps) {
  const superseded = passage.status === SUPERSEDED;
  return (
    <article
      id={evidenceElementId(passage.id)}
      tabIndex={-1}
      className={highlighted ? 'passage passage--highlighted' : 'passage'}
      aria-label={`Source ${passage.id}: ${passage.title}`}
    >
      <div className="passage__header">
        <span className="passage__id mono">{passage.id}</span>
        <h4 className="passage__title">{passage.title}</h4>
      </div>
      <div className="passage__badges">
        {superseded ? (
          <Badge tone="warning" icon="alert">
            Superseded revision
          </Badge>
        ) : (
          <Badge tone="neutral">{capitalize(passage.status)} revision</Badge>
        )}
        {cited ? (
          <Badge tone="success" icon="check">
            Cited in the answer
          </Badge>
        ) : (
          <Badge tone="neutral">Not cited</Badge>
        )}
      </div>
      <PassageFields passage={passage} />
      <p className="passage__text">{unwrapLines(passage.text)}</p>
    </article>
  );
}
