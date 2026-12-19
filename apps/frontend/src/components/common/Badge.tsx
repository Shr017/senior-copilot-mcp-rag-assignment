// A small label with an optional icon, coloured by tone.

import type { ReactNode } from 'react';
import type { Tone } from '../../lib/stepStatus';
import { Icon, type IconName } from '../icons/Icon';
import './Badge.css';

interface BadgeProps {
  tone: Tone;
  icon?: IconName;
  children: ReactNode;
}

export function Badge({ tone, icon, children }: BadgeProps) {
  return (
    <span className={`badge tone-${tone}`}>
      {icon !== undefined && <Icon name={icon} size={12} />}
      {children}
    </span>
  );
}
