// The application shell. It owns the conversation, the resources shared by
// several views, and what is selected, and hands each view what it shows.

import { useState } from 'react';
import { fetchConfig, fetchServers, refreshServers } from './api/client';
import { ChatPanel } from './components/chat/ChatPanel';
import { CorpusView } from './components/corpus/CorpusView';
import { EvidencePanel } from './components/evidence/EvidencePanel';
import { ExecutionPanel } from './components/execution/ExecutionPanel';
import { AppHeader, type AppView } from './components/layout/AppHeader';
import { ConnectionBanner } from './components/layout/ConnectionBanner';
import type { Region } from './components/layout/RegionTabs';
import { Workspace } from './components/layout/Workspace';
import { ToolsView } from './components/tools/ToolsView';
import { useCopilot } from './hooks/useCopilot';
import { useResource } from './hooks/useResource';
import { useReveal } from './hooks/useReveal';
import { useTheme } from './hooks/useTheme';
import { resolveCitation } from './lib/citations';
import {
  NO_SELECTION,
  selectCitation,
  selectedRun,
  selectRun,
  selectStep,
  type Selection,
} from './state/selection';
import './App.css';

export function App() {
  const config = useResource(fetchConfig);
  const servers = useResource(fetchServers);
  const copilot = useCopilot(config.reload);
  const { theme, toggleTheme } = useTheme();
  const [view, setView] = useState<AppView>('investigation');
  const [region, setRegion] = useState<Region>('chat');
  const [selection, setSelection] = useState<Selection>(NO_SELECTION);

  const { state } = copilot;
  const run = selectedRun(state, selection);
  useReveal(selection.reveal);

  const handleSend = (message: string): void => {
    copilot.sendMessage(message);
    setSelection(NO_SELECTION);
  };

  const handleNewConversation = (): void => {
    copilot.resetConversation();
    setSelection(NO_SELECTION);
    setView('investigation');
    setRegion('chat');
  };

  const handleRunSelect = (runId: string): void => {
    setSelection(selectRun(runId));
    setRegion('execution');
  };

  const handleCitationSelect = (runId: string, citationId: string): void => {
    const target = resolveCitation(state.runs[runId]?.evidence ?? null, citationId);
    if (target === null) {
      return;
    }
    setSelection((current) => selectCitation(current, runId, target));
    setRegion(target.kind === 'tool' ? 'execution' : 'evidence');
  };

  const handleReconnect = (): void => {
    config.reload();
    servers.reload();
  };

  return (
    <div className="app">
      <AppHeader
        config={config.resource}
        view={view}
        theme={theme}
        onViewChange={setView}
        onThemeToggle={toggleTheme}
        onNewConversation={handleNewConversation}
      />
      {config.resource.status === 'error' && (
        <ConnectionBanner message={config.resource.message} onRetry={handleReconnect} />
      )}
      <main className="app__main">
        {view === 'investigation' && (
          <Workspace
            activeRegion={region}
            onRegionChange={setRegion}
            chat={
              <ChatPanel
                state={state}
                busy={copilot.busy}
                config={config.resource}
                selectedRunId={run?.runId ?? null}
                onSend={handleSend}
                onCitationSelect={handleCitationSelect}
                onRunSelect={handleRunSelect}
                onDecide={copilot.decideApproval}
              />
            }
            execution={
              <ExecutionPanel
                run={run}
                approvals={state.approvals}
                servers={servers.resource}
                selectedStepId={selection.stepId}
                onStepSelect={(stepId) => {
                  if (run !== null) {
                    setSelection((current) => selectStep(current, run.runId, stepId));
                  }
                }}
                onDecide={copilot.decideApproval}
              />
            }
            evidence={
              <EvidencePanel
                run={run}
                highlightedId={selection.evidenceId}
                onCitationSelect={(citationId) => {
                  if (run !== null) {
                    handleCitationSelect(run.runId, citationId);
                  }
                }}
              />
            }
          />
        )}
        {view === 'tools' && (
          <ToolsView
            servers={servers.resource}
            onRefresh={() => servers.loadWith(refreshServers)}
            onRetry={servers.reload}
          />
        )}
        {view === 'corpus' && <CorpusView />}
      </main>
    </div>
  );
}
