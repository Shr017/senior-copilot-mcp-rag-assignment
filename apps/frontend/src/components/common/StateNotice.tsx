// The loading, empty and error state of a view, in one consistent form.

import type { ReactNode } from 'react';
import { Icon, type IconName } from '../icons/Icon';
import './StateNotice.css';

type StateKind = 'loading' | 'empty' | 'error';

interface StateNoticeProps {
  kind: StateKind;
  title: string;
  /** Further explanation, such as the error message. */
  children?: ReactNode;
  /** A control that resolves the state, such as a retry button. */
  action?: ReactNode;
}

const ICONS: Record<StateKind, IconName> = {
  loading: 'spinner',
  empty: 'info',
  error: 'alert',
};

// A loading state is announced politely and an error at once. An empty state
// is ordinary content and needs no live region.
const ROLES: Record<StateKind, 'status' | 'alert' | undefined> = {
  loading: 'status',
  empty: undefined,
  error: 'alert',
};

export function StateNotice({ kind, title, children, action }: StateNoticeProps) {
  return (
    <div className={`state-notice state-notice--${kind}`} role={ROLES[kind]}>
      <Icon name={ICONS[kind]} size={18} />
      <div className="state-notice__body">
        <p className="state-notice__title">{title}</p>
        {children !== undefined && <div className="state-notice__detail">{children}</div>}
        {action}
      </div>
    </div>
  );
}
