// Identifies the MCP server that handles a step, by monogram and name. A
// retrieval step has no server; it is tagged as the document index instead.

import { serverMonogram } from '../../lib/serverMark';
import { Icon } from '../icons/Icon';
import './ServerTag.css';

interface ServerTagProps {
  /** Name of the MCP server, or null for the document index. */
  server: string | null;
}

export function ServerTag({ server }: ServerTagProps) {
  if (server === null) {
    return (
      <span className="server-tag">
        <span className="server-tag__mark">
          <Icon name="document" size={12} />
        </span>
        <span className="server-tag__name">document index</span>
      </span>
    );
  }
  return (
    <span className="server-tag">
      <span className="server-tag__mark" aria-hidden="true">
        {serverMonogram(server)}
      </span>
      <span className="server-tag__name">{server}</span>
    </span>
  );
}
