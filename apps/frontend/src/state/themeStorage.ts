// The colour theme the reader chose, kept in the browser so that it is still
// in force on the next visit. Until a choice is made nothing is stored and the
// theme of the operating system applies.

export type Theme = 'light' | 'dark';

const STORAGE_KEY = 'operations-copilot.theme';

function isTheme(value: string | null): value is Theme {
  return value === 'light' || value === 'dark';
}

/** The stored choice, or null when none was made or storage is unavailable. */
export function readStoredTheme(): Theme | null {
  try {
    const value = window.localStorage.getItem(STORAGE_KEY);
    return isTheme(value) ? value : null;
  } catch {
    return null;
  }
}

/** Remember the choice. A browser that refuses storage keeps it for the visit only. */
export function storeTheme(theme: Theme): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, theme);
  } catch {
    // The choice still applies to this visit through the page's state.
  }
}
