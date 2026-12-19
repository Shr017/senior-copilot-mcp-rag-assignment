// Helpers shared by the tests: building application state from recorded
// events, and standing in for the backend at the fetch boundary.

import { vi } from 'vitest';
import type { RunEvent } from '../api/events';
import { runReducer, type CopilotAction } from '../state/runReducer';
import { INITIAL_STATE, type CopilotState, type RunView } from '../state/runState';

/** Fold actions into a state, starting from `state`. */
export function reduce(
  actions: CopilotAction[],
  state: CopilotState = INITIAL_STATE,
): CopilotState {
  return actions.reduce(runReducer, state);
}

/** Return the state after one turn whose stream delivered `events`. */
export function stateAfter(events: RunEvent[], state: CopilotState = INITIAL_STATE): CopilotState {
  return reduce(
    [
      { type: 'message_submitted', message: 'request' },
      ...events.map((event): CopilotAction => ({ type: 'event_received', event })),
    ],
    state,
  );
}

/** Return the view of the run that `events` describe. */
export function runAfter(events: RunEvent[]): RunView {
  const runId = events[0]?.run_id ?? '';
  const run = stateAfter(events).runs[runId];
  if (run === undefined) {
    throw new Error('The events did not start a run');
  }
  return run;
}

/** Return the first of several matches, failing the test when there is none. */
export function first<T>(items: T[]): T {
  const [item] = items;
  if (item === undefined) {
    throw new Error('Expected at least one match');
  }
  return item;
}

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

/** Encode events the way the backend writes them to the event stream. */
export function encodeSse(events: RunEvent[]): string {
  return events.map((event) => `event: ${event.type}\ndata: ${JSON.stringify(event)}\n\n`).join('');
}

/** Build a streaming response whose body arrives in the given text chunks. */
export function streamResponse(chunks: string[]): Response {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(encoder.encode(chunk));
      }
      controller.close();
    },
  });
  return new Response(body, { headers: { 'Content-Type': 'text/event-stream' } });
}

export interface ControlledStream {
  response: Response;
  /** Deliver more events to the reader of the response. */
  push: (events: RunEvent[]) => void;
  close: () => void;
  /** Break the connection, as a network failure would. */
  fail: () => void;
}

/** Build a streaming response whose events the test delivers one step at a time. */
export function controlledStream(): ControlledStream {
  const encoder = new TextEncoder();
  let controller: ReadableStreamDefaultController<Uint8Array> | null = null;
  const body = new ReadableStream<Uint8Array>({
    start(streamController) {
      controller = streamController;
    },
  });
  return {
    response: new Response(body, { headers: { 'Content-Type': 'text/event-stream' } }),
    push: (events) => controller?.enqueue(encoder.encode(encodeSse(events))),
    close: () => controller?.close(),
    fail: () => controller?.error(new TypeError('network error')),
  };
}

function pathOf(input: RequestInfo | URL): string {
  if (typeof input === 'string') {
    return input;
  }
  return input instanceof URL ? input.href : input.url;
}

export type RouteHandler = (init: RequestInit | undefined) => Response | Promise<Response>;

/**
 * Replace `fetch` with a stub that answers by method and path, for example
 * `{ 'GET /api/config': () => jsonResponse(config) }`. A request without a
 * route fails the way an unreachable backend does.
 */
export function stubBackend(routes: Record<string, RouteHandler>) {
  const fetchStub = vi.fn((input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const method = init?.method ?? 'GET';
    const path = pathOf(input);
    const handler = routes[`${method} ${path}`];
    if (handler === undefined) {
      return Promise.reject(new TypeError('Failed to fetch'));
    }
    return Promise.resolve(handler(init));
  });
  vi.stubGlobal('fetch', fetchStub);
  return fetchStub;
}
