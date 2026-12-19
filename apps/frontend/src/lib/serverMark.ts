// The mark that identifies an MCP server wherever it appears: the initials of
// the words in its name, such as "AM" for "alarm-management", on one of a few
// colours. Servers are discovered at run time, so the colour is derived from
// the name: the same server always gets the same colour.

const MAX_LETTERS = 3;

/** The number of server colours the design tokens define. */
export const SERVER_COLOR_COUNT = 5;

export function serverMonogram(serverName: string): string {
  return serverName
    .split(/[^A-Za-z0-9]+/)
    .filter((word) => word !== '')
    .map((word) => word.charAt(0).toUpperCase())
    .slice(0, MAX_LETTERS)
    .join('');
}

/** The colour of a server: a number from 1 to SERVER_COLOR_COUNT. */
export function serverColorIndex(serverName: string): number {
  let hash = 0;
  for (const character of serverName) {
    hash = (hash * 31 + (character.codePointAt(0) ?? 0)) >>> 0;
  }
  return (hash % SERVER_COLOR_COUNT) + 1;
}
