// The short mark that identifies an MCP server wherever it appears: the
// initials of the words in its name, such as "AM" for "alarm-management".

const MAX_LETTERS = 3;

export function serverMonogram(serverName: string): string {
  return serverName
    .split(/[^A-Za-z0-9]+/)
    .filter((word) => word !== '')
    .map((word) => word.charAt(0).toUpperCase())
    .slice(0, MAX_LETTERS)
    .join('');
}
