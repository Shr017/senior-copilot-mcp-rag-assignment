// Brings the element a followed citation points to into view and moves focus
// to it, so the reader lands on the cited source.

import { useEffect } from 'react';
import type { RevealRequest } from '../state/selection';

/**
 * Reveal the requested element after the regions have rendered.
 *
 * Every citation click creates a new request object, so clicking the same
 * citation twice reveals its source twice.
 */
export function useReveal(request: RevealRequest | null): void {
  useEffect(() => {
    if (request === null) {
      return;
    }
    const element = document.getElementById(request.elementId);
    if (element !== null) {
      element.scrollIntoView({ block: 'nearest', inline: 'nearest' });
      element.focus({ preventScroll: true });
    }
  }, [request]);
}
