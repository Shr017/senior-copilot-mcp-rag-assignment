// Entry point: mounts the application.

import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import { ErrorBoundary } from './components/common/ErrorBoundary';
import { applyThemeChoice } from './hooks/useTheme';
import { readStoredTheme } from './state/themeStorage';
import '@fontsource-variable/instrument-sans/wdth.css';
import '@fontsource-variable/jetbrains-mono/wght.css';
import './styles/tokens.css';
import './styles/tones.css';
import './styles/base.css';

applyThemeChoice(readStoredTheme());

const root = document.getElementById('root');
if (root === null) {
  throw new Error('The page has no #root element to mount the application in.');
}

createRoot(root).render(
  <StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </StrictMode>,
);
