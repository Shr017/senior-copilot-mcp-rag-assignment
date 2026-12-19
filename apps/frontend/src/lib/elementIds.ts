// DOM identifiers of the elements a citation can point to. The execution and
// evidence regions show one run at a time, so step and evidence identifiers
// are unique within the page.

export function stepElementId(stepId: string): string {
  return `step-${stepId}`;
}

export function evidenceElementId(evidenceId: string): string {
  return `evidence-${evidenceId}`;
}
