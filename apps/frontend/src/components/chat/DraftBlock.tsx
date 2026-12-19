// A draft prepared for review, such as a GitHub issue. The body is Markdown
// source and is shown as preformatted text, never interpreted as markup.

import type { Draft, DraftKind } from '../../api/types';
import { Badge } from '../common/Badge';

const KIND_LABELS: Record<DraftKind, string> = {
  github_issue: 'GitHub issue draft',
  work_order: 'Work order draft',
  escalation_summary: 'Escalation summary draft',
};

interface DraftBlockProps {
  draft: Draft;
}

export function DraftBlock({ draft }: DraftBlockProps) {
  const kind = KIND_LABELS[draft.kind];
  return (
    <section className="draft" aria-label={`${kind}: ${draft.title}`}>
      <div className="draft__header">
        <Badge tone="neutral" icon="pencil">
          {kind}
        </Badge>
        <span className="muted small">For review. Nothing has been sent.</span>
      </div>
      <p className="draft__title">{draft.title}</p>
      {draft.labels.length > 0 && (
        <ul className="draft__labels" aria-label="Labels">
          {draft.labels.map((label) => (
            <li key={label} className="draft__label">
              {label}
            </li>
          ))}
        </ul>
      )}
      <pre className="draft__body">{draft.body}</pre>
    </section>
  );
}
