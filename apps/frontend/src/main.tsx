// Entry point: mounts the application.

import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import { ErrorBoundary } from './components/common/ErrorBoundary';
import './styles/tokens.css';
import './styles/tones.css';
import './styles/base.css';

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
