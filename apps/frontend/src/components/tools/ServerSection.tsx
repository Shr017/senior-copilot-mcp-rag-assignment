// One MCP server: whether discovery reached it, what it reported about
// itself, and the tools it offers.

import { useId } from 'react';
import type { ServerDescriptor } from '../../api/types';
import { formatCount, formatTimestamp } from '../../lib/format';
import { Badge } from '../common/Badge';
import { ServerTag } from '../common/ServerTag';
import { ToolEntry } from './ToolEntry';

interface ServerSectionProps {
  server: ServerDescriptor;
}

export function ServerSection({ server }: ServerSectionProps) {
  const headingId = useId();
  const available = server.status === 'available';
  return (
    <section className="server" aria-labelledby={headingId}>
      <div className="server__header">
        <h3 id={headingId}>
          <ServerTag server={server.name} />
        </h3>
        {available ? (
          <Badge tone="success" icon="check">
            Available
          </Badge>
        ) : (
          <Badge tone="danger" icon="cross">
            Unavailable
          </Badge>
        )}
        <span className="muted small">{formatCount(server.tools.length, 'tool')}</span>
      </div>
      {server.error !== null && (
        <p className="server__error">
          <span className="visually-hidden">Reason: </span>
          {server.error}
        </p>
      )}
      <dl className="fields">
        <dt>URL</dt>
        <dd className="mono">{server.url}</dd>
        <dt>Protocol version</dt>
        <dd className="mono">{server.protocol_version ?? 'not reported'}</dd>
        <dt>Server version</dt>
        <dd className="mono">{server.server_version ?? 'not reported'}</dd>
        <dt>Checked</dt>
        <dd>{formatTimestamp(server.checked_at)}</dd>
      </dl>
      {server.instructions !== null && (
        <p className="server__instructions">{server.instructions}</p>
      )}
      {server.tools.length === 0 ? (
        <p className="muted small">
          {available ? 'The server offers no tools.' : 'No tools are known for this server.'}
        </p>
      ) : (
        <ul className="server__tools">
          {server.tools.map((tool) => (
            <ToolEntry key={tool.name} tool={tool} />
          ))}
        </ul>
      )}
    </section>
  );
}
