import { describe, expect, it, vi } from 'vitest';
import { readStoredTheme, storeTheme } from './themeStorage';

const KEY = 'operations-copilot.theme';

describe('the stored theme', () => {
  it('is absent until a choice is stored', () => {
    expect(readStoredTheme()).toBeNull();

    storeTheme('dark');

    expect(readStoredTheme()).toBe('dark');
  });

  it('ignores a stored value that is not a theme', () => {
    window.localStorage.setItem(KEY, 'sepia');

    expect(readStoredTheme()).toBeNull();
  });

  it('reports no choice when the browser refuses access to storage', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('The operation is insecure.', 'SecurityError');
    });

    expect(readStoredTheme()).toBeNull();
  });

  it('does not fail when the choice cannot be stored', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('The quota has been exceeded.', 'QuotaExceededError');
    });

    expect(() => storeTheme('dark')).not.toThrow();
  });
});
