// Names the MCP server that handled a step or tool call, with its monogram
// on the colour of that server, so that a chain across servers is visible at
// a glance. Document retrieval is not an MCP call and is labelled as such.

import { serverColorIndex, serverMonogram } from '../../lib/serverMark';
import { Icon } from '../icons/Icon';
import './ServerTag.css';

interface ServerTagProps {
  /** Name of the MCP server, or null for the document index. */
  server: string | null;
}

export function ServerTag({ server }: ServerTagProps) {
  if (server === null) {
    return (
      <span className="server-tag server-tag--documents">
        <span className="server-tag__mark">
          <Icon name="document" size={12} />
        </span>
        <span className="server-tag__name">document index</span>
      </span>
    );
  }
  return (
    <span className={`server-tag server-tag--${serverColorIndex(server)}`}>
      <span className="server-tag__mark" aria-hidden="true">
        {serverMonogram(server)}
      </span>
      <span className="server-tag__name">{server}</span>
    </span>
  );
}
