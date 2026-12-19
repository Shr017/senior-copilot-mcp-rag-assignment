// The chat region: the conversation so far, example requests before the
// first message, and the message input.

import { useEffect, useRef } from 'react';
import type { AppConfig, ApprovalDecision } from '../../api/types';
import type { Resource } from '../../hooks/useResource';
import type { CopilotState } from '../../state/runState';
import { ChatTurn } from './ChatTurn';
import { Composer } from './Composer';
import { SuggestedPrompts } from './SuggestedPrompts';
import './ChatPanel.css';

/** What happens to a request, in order; shown before the first one is sent. */
const METHOD = ['Plan the steps', 'Call MCP tools', 'Retrieve documents', 'Cite every statement'];

interface ChatPanelProps {
  state: CopilotState;
  busy: boolean;
  config: Resource<AppConfig>;
  /** The run shown in the execution and evidence regions. */
  selectedRunId: string | null;
  onSend: (message: string) => void;
  onCitationSelect: (runId: string, citationId: string) => void;
  onRunSelect: (runId: string) => void;
  onDecide: (approvalId: string, decision: ApprovalDecision) => void;
}

export function ChatPanel({
  state,
  busy,
  config,
  selectedRunId,
  onSend,
  onCitationSelect,
  onRunSelect,
  onDecide,
}: ChatPanelProps) {
  const latestTurn = useRef<HTMLLIElement>(null);
  const turnCount = state.turns.length;

  // A new turn is brought to the top of the list, so its answer can be read
  // from the start as it fills in below.
  useEffect(() => {
    latestTurn.current?.scrollIntoView({ block: 'start' });
  }, [turnCount]);

  return (
    <div className="chat">
      <div className="chat__scroll">
        {turnCount === 0 ? (
          <div className="chat__welcome">
            <p className="chat__lead">Ask about alarms, assets and operating procedures.</p>
            <p className="chat__intro muted">
              The copilot plans tool calls across the MCP servers, retrieves the applicable
              documents, and answers with a citation for every statement.
            </p>
            <ol className="method" aria-label="How a request is answered">
              {METHOD.map((stage, index) => (
                <li key={stage} className="method__stage">
                  <span className="method__number" aria-hidden="true">
                    {index + 1}
                  </span>
                  {stage}
                </li>
              ))}
            </ol>
            <SuggestedPrompts config={config} disabled={busy} onPromptSelect={onSend} />
          </div>
        ) : (
          <ol className="chat__turns">
            {state.turns.map((turn, index) => {
              const run = turn.runId === null ? null : (state.runs[turn.runId] ?? null);
              return (
                <li
                  key={index}
                  className="turn"
                  ref={index === turnCount - 1 ? latestTurn : undefined}
                >
                  <ChatTurn
                    turn={turn}
                    run={run}
                    approvals={state.approvals}
                    selected={run !== null && run.runId === selectedRunId}
                    busy={busy}
                    onCitationSelect={onCitationSelect}
                    onRunSelect={onRunSelect}
                    onPromptSelect={onSend}
                    onDecide={onDecide}
                  />
                </li>
              );
            })}
          </ol>
        )}
      </div>
      <Composer busy={busy} onSend={onSend} />
    </div>
  );
}
