// Connects the reducer to the backend: sends messages, feeds the event stream
// into the reducer, posts approval decisions, and restores the conversation
// after a page reload.

import { useCallback, useEffect, useReducer, useRef } from 'react';
import { streamChat } from '../api/chatStream';
import { ApiError, describeError, fetchConversation, postApprovalDecision } from '../api/client';
import type { RunEvent } from '../api/events';
import type { ApprovalDecision, ApprovalStatus } from '../api/types';
import { isRecord } from '../lib/guards';
import {
  clearConversationId,
  readConversationId,
  writeConversationId,
} from '../state/conversationStorage';
import { runReducer } from '../state/runReducer';
import { INITIAL_STATE, type CopilotState } from '../state/runState';

const CLIENT_ERROR_MIN = 400;
const CLIENT_ERROR_MAX = 499;
const STREAM_ENDED_EARLY = 'The connection closed before the run finished.';

const APPROVAL_STATUSES: readonly ApprovalStatus[] = [
  'pending',
  'executing',
  'executed',
  'rejected',
  'failed',
  'expired',
];

/** Read the state of the approval request from a refused decision, if the backend named it. */
export function reportedApprovalStatus(error: unknown): ApprovalStatus | null {
  if (!(error instanceof ApiError) || !isRecord(error.details)) {
    return null;
  }
  const reported = error.details.approval_status;
  return APPROVAL_STATUSES.find((status) => status === reported) ?? null;
}

export interface Copilot {
  state: CopilotState;
  /** True while a run is streaming. Only one run is in flight at a time. */
  busy: boolean;
  sendMessage: (message: string) => void;
  decideApproval: (approvalId: string, decision: ApprovalDecision) => void;
  resetConversation: () => void;
}

/**
 * Own the conversation state.
 *
 * `onStreamFailure` is called when a chat request fails in transit, so the
 * caller can check whether the backend is still reachable. It must be a
 * stable function.
 */
export function useCopilot(onStreamFailure: () => void): Copilot {
  const [state, dispatch] = useReducer(runReducer, INITIAL_STATE);
  const streamController = useRef<AbortController | null>(null);
  const { conversationId } = state;

  useEffect(() => {
    const stored = readConversationId();
    if (stored === null) {
      return;
    }
    const controller = new AbortController();
    fetchConversation(stored, controller.signal).then(
      (conversation) => {
        dispatch({
          type: 'conversation_restored',
          conversationId: conversation.conversation_id,
          records: conversation.runs,
          approvals: conversation.approvals,
        });
      },
      (error: unknown) => {
        // A 4xx answer means the stored identifier is no good. Any other
        // failure may be temporary, so the identifier is kept.
        if (
          error instanceof ApiError &&
          error.status >= CLIENT_ERROR_MIN &&
          error.status <= CLIENT_ERROR_MAX
        ) {
          clearConversationId();
        }
      },
    );
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (conversationId !== null) {
      writeConversationId(conversationId);
    }
  }, [conversationId]);

  useEffect(() => () => streamController.current?.abort(), []);

  const sendMessage = useCallback(
    (message: string) => {
      const controller = new AbortController();
      streamController.current = controller;
      let completed = false;
      const onEvent = (event: RunEvent): void => {
        if (event.type === 'run_completed') {
          completed = true;
        }
        dispatch({ type: 'event_received', event });
      };
      dispatch({ type: 'message_submitted', message });
      streamChat(
        conversationId === null ? { message } : { message, conversation_id: conversationId },
        onEvent,
        controller.signal,
      ).then(
        () => {
          if (!controller.signal.aborted) {
            dispatch({ type: 'stream_closed', error: completed ? null : STREAM_ENDED_EARLY });
          }
        },
        (error: unknown) => {
          if (!controller.signal.aborted) {
            dispatch({ type: 'stream_closed', error: describeError(error) });
            onStreamFailure();
          }
        },
      );
    },
    [conversationId, onStreamFailure],
  );

  const decideApproval = useCallback((approvalId: string, decision: ApprovalDecision) => {
    dispatch({ type: 'approval_submitted', approvalId });
    postApprovalDecision(approvalId, decision).then(
      (outcome) => dispatch({ type: 'approval_decided', outcome }),
      (error: unknown) => {
        dispatch({
          type: 'approval_request_failed',
          approvalId,
          message: describeError(error),
          at: new Date().toISOString(),
          status: reportedApprovalStatus(error),
        });
      },
    );
  }, []);

  const resetConversation = useCallback(() => {
    streamController.current?.abort();
    clearConversationId();
    dispatch({ type: 'conversation_reset' });
  }, []);

  return {
    state,
    busy: state.turns.at(-1)?.streaming === true,
    sendMessage,
    decideApproval,
    resetConversation,
  };
}
