// The application header: mark and name, the switch between the three views,
// the mode badge, the theme switch, and the control that starts a new
// conversation.

import type { AppConfig } from '../../api/types';
import type { Resource } from '../../hooks/useResource';
import type { Theme } from '../../state/themeStorage';
import { Icon } from '../icons/Icon';
import { BrandMark } from './BrandMark';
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
  theme: Theme;
  onViewChange: (view: AppView) => void;
  onThemeToggle: () => void;
  onNewConversation: () => void;
}

export function AppHeader({
  config,
  view,
  theme,
  onViewChange,
  onThemeToggle,
  onNewConversation,
}: AppHeaderProps) {
  const otherTheme: Theme = theme === 'dark' ? 'light' : 'dark';
  return (
    <header className="app-header">
      <div className="app-header__brand">
        <BrandMark />
        <h1 className="app-header__name">
          Operations <span className="app-header__name-second">Copilot</span>
        </h1>
      </div>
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
        <button
          type="button"
          className="app-header__theme"
          aria-label={`Switch to the ${otherTheme} theme`}
          title={`Switch to the ${otherTheme} theme`}
          onClick={onThemeToggle}
        >
          <Icon name={theme === 'dark' ? 'sun' : 'moon'} size={18} />
        </button>
        <button type="button" className="app-header__new" onClick={onNewConversation}>
          <Icon name="plus" />
          New conversation
        </button>
      </div>
    </header>
  );
}
