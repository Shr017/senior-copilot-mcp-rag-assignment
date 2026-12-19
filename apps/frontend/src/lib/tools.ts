// Lookups in the tool catalogue returned by MCP discovery.

import type { ServerDescriptor, ToolDescriptor } from '../api/types';

/** Find the descriptor of `server.tool`, or null when discovery does not list it. */
export function findTool(
  servers: readonly ServerDescriptor[],
  serverName: string,
  toolName: string,
): ToolDescriptor | null {
  const server = servers.find((candidate) => candidate.name === serverName);
  return server?.tools.find((candidate) => candidate.name === toolName) ?? null;
}
