// Formatting of durations, timestamps, scores and counts for display.

const MS_PER_SECOND = 1000;
const SECONDS_PER_MINUTE = 60;

/** Format a duration: "85 ms", "2.31 s" or "1 min 12 s". */
export function formatDuration(milliseconds: number | null): string {
  if (milliseconds === null) {
    return 'no timing';
  }
  if (milliseconds < MS_PER_SECOND) {
    return `${Math.round(milliseconds)} ms`;
  }
  const seconds = milliseconds / MS_PER_SECOND;
  if (seconds < SECONDS_PER_MINUTE) {
    return `${seconds.toFixed(2)} s`;
  }
  const minutes = Math.floor(seconds / SECONDS_PER_MINUTE);
  return `${minutes} min ${Math.round(seconds - minutes * SECONDS_PER_MINUTE)} s`;
}

/** Format an ISO 8601 timestamp as "2026-07-01 08:15:42 UTC". */
export function formatTimestamp(iso: string | null): string {
  if (iso === null) {
    return 'not recorded';
  }
  const time = Date.parse(iso);
  if (Number.isNaN(time)) {
    return iso;
  }
  return `${new Date(time).toISOString().slice(0, 19).replace('T', ' ')} UTC`;
}

/** Format a retrieval score with three decimals, or a dash when it is absent. */
export function formatScore(score: number | null): string {
  return score === null ? '-' : score.toFixed(3);
}

/** Format a count with its noun: "1 attempt", "3 attempts". */
export function formatCount(count: number, singular: string, plural = `${singular}s`): string {
  return `${count} ${count === 1 ? singular : plural}`;
}

/** Turn an identifier such as "operating_procedure" into "operating procedure". */
export function humanize(identifier: string): string {
  return identifier.replaceAll('_', ' ');
}

/** Return the text with its first letter in upper case. */
export function capitalize(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}
