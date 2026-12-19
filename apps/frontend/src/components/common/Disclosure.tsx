// A section that is collapsed until its heading is activated. The content is
// rendered only while open, which keeps large or recursive content cheap.

import { useId, useState, type ReactNode } from 'react';
import { Icon } from '../icons/Icon';
import './Disclosure.css';

interface DisclosureProps {
  label: ReactNode;
  defaultOpen?: boolean;
  children: ReactNode;
}

export function Disclosure({ label, defaultOpen = false, children }: DisclosureProps) {
  const [open, setOpen] = useState(defaultOpen);
  const contentId = useId();
  return (
    <div className="disclosure">
      <button
        type="button"
        className="disclosure__toggle"
        aria-expanded={open}
        aria-controls={open ? contentId : undefined}
        onClick={() => setOpen(!open)}
      >
        <Icon name={open ? 'chevron-down' : 'chevron-right'} size={14} />
        {label}
      </button>
      {open && (
        <div id={contentId} className="disclosure__content">
          {children}
        </div>
      )}
    </div>
  );
}
