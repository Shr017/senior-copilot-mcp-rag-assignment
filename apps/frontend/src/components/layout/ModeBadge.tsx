// Shows how the copilot plans and writes answers: with a language model,
// named here, or offline with the rule-based planner and the template
// synthesizer.

import type { AppConfig } from '../../api/types';
import type { Resource } from '../../hooks/useResource';
import { Badge } from '../common/Badge';

interface ModeBadgeProps {
  config: Resource<AppConfig>;
}

export function ModeBadge({ config }: ModeBadgeProps) {
  if (config.status === 'loading') {
    return <Badge tone="neutral">Checking mode</Badge>;
  }
  if (config.status === 'error') {
    return (
      <Badge tone="danger" icon="alert">
        Mode unknown
      </Badge>
    );
  }
  const { mode, llm } = config.data;
  if (mode === 'offline') {
    return <Badge tone="neutral">Offline mode</Badge>;
  }
  return <Badge tone="info">Model: {llm.model ?? llm.provider}</Badge>;
}
