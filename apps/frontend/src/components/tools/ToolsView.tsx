// The discovery view: every MCP server the copilot knows, its status, and
// the tools and schemas it advertised. Nothing here is hard-coded; the list
// is what the backend found when it last asked the servers.

import type { ServerDescriptor } from '../../api/types';
import type { Resource } from '../../hooks/useResource';
import { StateNotice } from '../common/StateNotice';
import { Icon } from '../icons/Icon';
import { ServerSection } from './ServerSection';
import './ToolsView.css';

interface ToolsViewProps {
  servers: Resource<ServerDescriptor[]>;
  /** Ask the backend to run discovery again. */
  onRefresh: () => void;
  /** Load the last discovery result again after a failure. */
  onRetry: () => void;
}

export function ToolsView({ servers, onRefresh, onRetry }: ToolsViewProps) {
  return (
    <div className="tools-view">
      <div className="tools-view__header">
        <h2>MCP servers and tools</h2>
        <button
          type="button"
          className="button"
          disabled={servers.status === 'loading'}
          onClick={onRefresh}
        >
          <Icon name="refresh" />
          Run discovery again
        </button>
      </div>
      <p className="tools-view__intro muted">
        Tools are discovered from the servers at run time. The planner chooses among them by their
        descriptions and input schemas.
      </p>

      {servers.status === 'loading' && <StateNotice kind="loading" title="Discovering tools" />}
      {servers.status === 'error' && (
        <StateNotice
          kind="error"
          title="The servers could not be listed"
          action={
            <button type="button" className="button" onClick={onRetry}>
              Try again
            </button>
          }
        >
          {servers.message}
        </StateNotice>
      )}
      {servers.status === 'ready' && servers.data.length === 0 && (
        <StateNotice kind="empty" title="No MCP server is configured" />
      )}
      {servers.status === 'ready' &&
        servers.data.map((server) => <ServerSection key={server.name} server={server} />)}
    </div>
  );
}
