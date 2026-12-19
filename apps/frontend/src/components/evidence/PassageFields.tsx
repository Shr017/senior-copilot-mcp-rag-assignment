// The metadata of a retrieved passage: which document and revision it comes
// from, where in the source it stands, and how the search scored it.

import type { DocumentEvidence } from '../../api/types';
import { describeSourcePosition } from '../../lib/citations';
import { formatScore, humanize } from '../../lib/format';

interface PassageFieldsProps {
  passage: DocumentEvidence;
}

export function PassageFields({ passage }: PassageFieldsProps) {
  return (
    <dl className="fields">
      <dt>Document</dt>
      <dd>
        <span className="mono">{passage.doc_id}</span>, revision {passage.revision},{' '}
        {humanize(passage.doc_type)}
      </dd>
      <dt>Section</dt>
      <dd>
        {passage.section_path.length === 0
          ? 'before the first heading'
          : passage.section_path.join(' > ')}
      </dd>
      <dt>Source</dt>
      <dd>
        <span className="mono">{passage.source_file}</span>, {describeSourcePosition(passage)}
      </dd>
      <dt>Scores</dt>
      <dd className="mono">
        fused {formatScore(passage.fused_score)}, dense {formatScore(passage.dense_score)}, lexical{' '}
        {formatScore(passage.lexical_score)}
      </dd>
    </dl>
  );
}
