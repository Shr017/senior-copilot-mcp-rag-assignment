// Citations: resolving the identifiers an answer cites (T1, D2) to the
// evidence they stand for.

import type {
  Answer,
  DocumentEvidence,
  EvidenceBundle,
  Statement,
  ToolEvidence,
} from '../api/types';

export type CitationTarget =
  { kind: 'tool'; evidence: ToolEvidence } | { kind: 'document'; evidence: DocumentEvidence };

/** Find the evidence a citation refers to, or null when the bundle has none. */
export function resolveCitation(
  evidence: EvidenceBundle | null,
  citationId: string,
): CitationTarget | null {
  if (evidence === null) {
    return null;
  }
  const tool = evidence.tools.find((item) => item.id === citationId);
  if (tool !== undefined) {
    return { kind: 'tool', evidence: tool };
  }
  const document = evidence.documents.find((item) => item.id === citationId);
  if (document !== undefined) {
    return { kind: 'document', evidence: document };
  }
  return null;
}

/** Describe a citation target in words, for labels and tooltips. */
export function describeCitation(target: CitationTarget): string {
  if (target.kind === 'tool') {
    return `${target.evidence.server}.${target.evidence.tool}`;
  }
  return target.evidence.citation;
}

/** Return every statement of an answer, in reading order. */
export function answerStatements(answer: Answer): Statement[] {
  return [
    answer.summary,
    ...answer.findings,
    ...answer.contributing_factors,
    ...answer.recommended_actions,
    ...answer.evidence_influence,
    ...answer.conflicts,
  ];
}

/** Return the identifiers that at least one statement of the answer cites. */
export function citedEvidenceIds(answer: Answer | null): Set<string> {
  const cited = new Set<string>();
  if (answer === null) {
    return cited;
  }
  for (const statement of answerStatements(answer)) {
    for (const citationId of statement.citations) {
      cited.add(citationId);
    }
  }
  return cited;
}

/** Say where in its source file a passage stands: a page, a line or a line range. */
export function describeSourcePosition(passage: DocumentEvidence): string {
  if (passage.page !== null) {
    return `page ${passage.page}`;
  }
  if (passage.start_line === null || passage.end_line === null) {
    return 'position not recorded';
  }
  if (passage.start_line === passage.end_line) {
    return `line ${passage.start_line}`;
  }
  return `lines ${passage.start_line}-${passage.end_line}`;
}
