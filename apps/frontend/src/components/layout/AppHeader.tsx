// The application header: product name, the switch between the three views,
// the mode badge, and the control that starts a new conversation.

import type { AppConfig } from '../../api/types';
import type { Resource } from '../../hooks/useResource';
import { Icon } from '../icons/Icon';
import { ModeBadge } from './ModeBadge';
import './AppHeader.css';

export type AppView = 'investigation' | 'tools' | 'corpus';

const VIEWS: { id: AppView; label: string }[] = [
  { id: 'investigation', label: 'Investigation' },
  { id: 'tools', label: 'MCP tools' },
  { id: 'corpus', label: 'Documents' },
];

interface AppHeaderProps {
  config: Resource<AppConfig>;
  view: AppView;
  onViewChange: (view: AppView) => void;
  onNewConversation: () => void;
}

export function AppHeader({ config, view, onViewChange, onNewConversation }: AppHeaderProps) {
  return (
    <header className="app-header">
      <h1 className="app-header__name">Operations Copilot</h1>
      <nav className="app-header__views" aria-label="Views">
        {VIEWS.map((item) => (
          <button
            key={item.id}
            type="button"
            className="app-header__view"
            aria-current={item.id === view ? 'page' : undefined}
            onClick={() => onViewChange(item.id)}
          >
            {item.label}
          </button>
        ))}
      </nav>
      <div className="app-header__status">
        <ModeBadge config={config} />
        <button type="button" className="button" onClick={onNewConversation}>
          <Icon name="plus" />
          New conversation
        </button>
      </div>
    </header>
  );
}
