// A passage that retrieval found but withheld from the language model,
// because it contains instruction-like text. Its text stays collapsed until
// the reader asks for it, and is only ever shown as plain text.

import type { DocumentEvidence } from '../../api/types';
import { unwrapLines } from '../../lib/text';
import { Badge } from '../common/Badge';
import { Disclosure } from '../common/Disclosure';
import { PassageFields } from './PassageFields';

interface WithheldPassageProps {
  passage: DocumentEvidence;
}

export function WithheldPassage({ passage }: WithheldPassageProps) {
  return (
    <article className="passage passage--withheld" aria-label={`Withheld: ${passage.title}`}>
      <div className="passage__header">
        <span className="passage__id mono">{passage.id}</span>
        <h4 className="passage__title">{passage.title}</h4>
      </div>
      <div className="passage__badges">
        <Badge tone="danger" icon="shield">
          Withheld from the model
        </Badge>
      </div>
      <PassageFields passage={passage} />
      <div>
        <p className="small">Why it was withheld:</p>
        <ul className="passage__findings">
          {passage.injection_findings.map((finding, index) => (
            <li key={index}>{finding}</li>
          ))}
        </ul>
      </div>
      <Disclosure label="Show withheld text">
        <p className="passage__text">{unwrapLines(passage.text)}</p>
      </Disclosure>
    </article>
  );
}
