// The colour theme of the page. It follows the operating system until the
// reader chooses one; the choice is put on the root element, where the design
// tokens read it, and is remembered for the next visit.

import { useCallback, useEffect, useState, useSyncExternalStore } from 'react';
import { readStoredTheme, storeTheme, type Theme } from '../state/themeStorage';

const DARK_QUERY = '(prefers-color-scheme: dark)';

function systemPrefersDark(): boolean {
  // Not every environment that renders the page offers matchMedia.
  return typeof window.matchMedia === 'function' && window.matchMedia(DARK_QUERY).matches;
}

function subscribeToSystemTheme(onChange: () => void): () => void {
  if (typeof window.matchMedia !== 'function') {
    return () => undefined;
  }
  const query = window.matchMedia(DARK_QUERY);
  query.addEventListener('change', onChange);
  return () => query.removeEventListener('change', onChange);
}

/**
 * Put the reader's choice on the root element, or remove it so that the
 * operating system decides. Also called once before the first render, so the
 * page does not appear in the wrong theme first.
 */
export function applyThemeChoice(choice: Theme | null): void {
  const root = document.documentElement;
  if (choice === null) {
    delete root.dataset.theme;
  } else {
    root.dataset.theme = choice;
  }
}

export interface ThemeControl {
  theme: Theme;
  toggleTheme: () => void;
}

export function useTheme(): ThemeControl {
  const [choice, setChoice] = useState<Theme | null>(readStoredTheme);
  const systemDark = useSyncExternalStore(subscribeToSystemTheme, systemPrefersDark);
  const theme: Theme = choice ?? (systemDark ? 'dark' : 'light');

  useEffect(() => {
    applyThemeChoice(choice);
  }, [choice]);

  const toggleTheme = useCallback(() => {
    const next: Theme = theme === 'dark' ? 'light' : 'dark';
    storeTheme(next);
    setChoice(next);
  }, [theme]);

  return { theme, toggleTheme };
}
