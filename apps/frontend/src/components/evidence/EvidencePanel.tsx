// The evidence region: what the answer of the selected run was allowed to
// rest on. Retrieved passages with their sources and scores, passages that
// were withheld, conflicts between sources, tool results, and gaps.

import type { RetrievalConfidence } from '../../api/types';
import { citedEvidenceIds, resolveCitation } from '../../lib/citations';
import { capitalize } from '../../lib/format';
import type { Tone } from '../../lib/stepStatus';
import type { RunView } from '../../state/runState';
import { Badge } from '../common/Badge';
import { CitationMarker } from '../common/CitationMarker';
import { StateNotice } from '../common/StateNotice';
import { PassageCard } from './PassageCard';
import { ToolEvidenceList } from './ToolEvidenceList';
import { WithheldPassage } from './WithheldPassage';
import './EvidencePanel.css';

const CONFIDENCE_TONES: Record<RetrievalConfidence, Tone> = {
  high: 'success',
  medium: 'warning',
  low: 'danger',
  none: 'danger',
};

interface EvidencePanelProps {
  run: RunView | null;
  /** The passage a followed citation points to. */
  highlightedId: string | null;
  onCitationSelect: (citationId: string) => void;
}

export function EvidencePanel({ run, highlightedId, onCitationSelect }: EvidencePanelProps) {
  if (run === null) {
    return (
      <div className="evidence">
        <h2>Evidence</h2>
        <StateNotice kind="empty" title="No evidence yet">
          The documents and tool results behind an answer appear here.
        </StateNotice>
      </div>
    );
  }
  const { evidence } = run;
  if (evidence === null) {
    return (
      <div className="evidence">
        <h2>Evidence</h2>
        {run.finished || run.failure !== null ? (
          <StateNotice kind="empty" title="This run gathered no evidence" />
        ) : (
          <StateNotice kind="loading" title="Gathering evidence">
            The evidence is assembled once every step has finished.
          </StateNotice>
        )}
      </div>
    );
  }

  const cited = citedEvidenceIds(run.answer);
  return (
    <div className="evidence">
      <h2>Evidence</h2>

      <section className="evidence__section" aria-labelledby="evidence-retrieval">
        <h3 id="evidence-retrieval">Document retrieval</h3>
        {evidence.retrieval_query === null || evidence.retrieval_confidence === null ? (
          <p className="muted small">This run did not search the documents.</p>
        ) : (
          <dl className="fields">
            <dt>Query</dt>
            <dd className="mono">{evidence.retrieval_query}</dd>
            <dt>Confidence</dt>
            <dd>
              <Badge tone={CONFIDENCE_TONES[evidence.retrieval_confidence]}>
                {capitalize(evidence.retrieval_confidence)}
              </Badge>
            </dd>
          </dl>
        )}
      </section>

      {evidence.conflicts.length > 0 && (
        <section className="evidence__section" aria-labelledby="evidence-conflicts">
          <h3 id="evidence-conflicts">Conflicts ({evidence.conflicts.length})</h3>
          <ul className="evidence__list">
            {evidence.conflicts.map((conflict, index) => (
              <li key={index} className="evidence__conflict">
                <span>{conflict.description}</span>
                <span className="evidence__sources">
                  {conflict.evidence_ids.map((evidenceId) => (
                    <CitationMarker
                      key={evidenceId}
                      citationId={evidenceId}
                      target={resolveCitation(evidence, evidenceId)}
                      onSelect={onCitationSelect}
                    />
                  ))}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="evidence__section" aria-labelledby="evidence-passages">
        <h3 id="evidence-passages">Retrieved passages ({evidence.documents.length})</h3>
        {evidence.documents.length === 0 && (
          <p className="muted small">No passage was retrieved for this run.</p>
        )}
        {evidence.documents.map((passage) => (
          <PassageCard
            key={passage.id}
            passage={passage}
            cited={cited.has(passage.id)}
            highlighted={passage.id === highlightedId}
          />
        ))}
      </section>

      {evidence.quarantined.length > 0 && (
        <section className="evidence__section" aria-labelledby="evidence-withheld">
          <h3 id="evidence-withheld">Withheld passages ({evidence.quarantined.length})</h3>
          <p className="muted small">
            These passages matched the search but contain instruction-like text. They were not given
            to the language model and cannot be cited.
          </p>
          {evidence.quarantined.map((passage) => (
            <WithheldPassage key={passage.id} passage={passage} />
          ))}
        </section>
      )}

      <section className="evidence__section" aria-labelledby="evidence-tools">
        <h3 id="evidence-tools">Tool results ({evidence.tools.length})</h3>
        {evidence.tools.length === 0 ? (
          <p className="muted small">No tool result was obtained in this run.</p>
        ) : (
          <ToolEvidenceList
            tools={evidence.tools}
            cited={cited}
            onCitationSelect={onCitationSelect}
          />
        )}
      </section>

      {evidence.gaps.length > 0 && (
        <section className="evidence__section" aria-labelledby="evidence-gaps">
          <h3 id="evidence-gaps">Gaps ({evidence.gaps.length})</h3>
          <ul className="evidence__list evidence__list--bulleted">
            {evidence.gaps.map((gap, index) => (
              <li key={index}>{gap}</li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
