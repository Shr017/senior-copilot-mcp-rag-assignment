// The structured answer of a run: summary, findings, contributing factors,
// recommended actions, the influence of the documents, conflicts, gaps,
// confidence and drafts. Every statement shows the sources it cites.

import type { Answer, Confidence, EvidenceBundle } from '../../api/types';
import { capitalize } from '../../lib/format';
import type { Tone } from '../../lib/stepStatus';
import { Badge } from '../common/Badge';
import { DraftBlock } from './DraftBlock';
import { StatementList } from './StatementList';
import { StatementView } from './StatementView';
import './AnswerView.css';

const CONFIDENCE_TONES: Record<Confidence, Tone> = {
  high: 'success',
  medium: 'warning',
  low: 'danger',
};

const SYNTHESIZER_NOTES: Record<Answer['synthesizer'], string> = {
  llm: 'Written by the language model from the evidence of this run.',
  template: 'Composed from the evidence of this run by fixed rules, without a language model.',
};

interface AnswerViewProps {
  answer: Answer;
  evidence: EvidenceBundle | null;
  onCitationSelect: (citationId: string) => void;
}

export function AnswerView({ answer, evidence, onCitationSelect }: AnswerViewProps) {
  const lists = { evidence, onCitationSelect };
  return (
    <article className="answer" aria-label="Answer">
      <p className="answer__summary">
        <StatementView
          statement={answer.summary}
          evidence={evidence}
          onCitationSelect={onCitationSelect}
        />
      </p>
      <StatementList title="Findings" statements={answer.findings} {...lists} />
      <StatementList
        title="Contributing factors"
        statements={answer.contributing_factors}
        {...lists}
      />
      <StatementList
        title="Recommended actions"
        statements={answer.recommended_actions}
        ordered
        {...lists}
      />
      <StatementList
        title="How the documents influenced the recommendation"
        statements={answer.evidence_influence}
        {...lists}
      />
      <StatementList title="Conflicts" statements={answer.conflicts} {...lists} />
      {answer.gaps.length > 0 && (
        <section className="answer__section">
          <h4>Gaps</h4>
          <ul className="answer__list">
            {answer.gaps.map((gap, index) => (
              <li key={index}>{gap}</li>
            ))}
          </ul>
        </section>
      )}
      <section className="answer__section">
        <h4>Confidence</h4>
        <p className="answer__confidence">
          <Badge tone={CONFIDENCE_TONES[answer.confidence]}>{capitalize(answer.confidence)}</Badge>
          <span>{answer.confidence_reason}</span>
        </p>
      </section>
      {answer.drafts.map((draft, index) => (
        <DraftBlock key={index} draft={draft} />
      ))}
      <p className="muted small">{SYNTHESIZER_NOTES[answer.synthesizer]}</p>
    </article>
  );
}
