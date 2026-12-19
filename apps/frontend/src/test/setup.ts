// Test setup: DOM matchers, cleanup between tests, and the one browser API
// that jsdom does not implement.

import '@testing-library/jest-dom/vitest';
import { cleanup } from '@testing-library/react';
import { afterEach, vi } from 'vitest';

Element.prototype.scrollIntoView = vi.fn();

afterEach(() => {
  cleanup();
  window.sessionStorage.clear();
});
