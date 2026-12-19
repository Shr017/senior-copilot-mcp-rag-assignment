// Starts a run with `POST /api/chat` and delivers its events as they arrive.

import { ApiError, sendRequest } from './client';
import { parseRunEvent, type RunEvent } from './events';
import { SseParser } from './sse';
import type { ChatRequest } from './types';

export const STREAM_INTERRUPTED = 'STREAM_INTERRUPTED';

/**
 * Post a chat request and call `onEvent` for every run event of the response.
 *
 * Resolves when the backend closes the stream. Rejects with ApiError when the
 * request is refused or the connection is lost, and with the browser's
 * AbortError when `signal` is aborted.
 */
export async function streamChat(
  request: ChatRequest,
  onEvent: (event: RunEvent) => void,
  signal: AbortSignal,
): Promise<void> {
  const response = await sendRequest('/api/chat', {
    method: 'POST',
    headers: { Accept: 'text/event-stream', 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
    signal,
  });
  if (response.body === null) {
    throw new ApiError(response.status, STREAM_INTERRUPTED, 'The backend sent no event stream.');
  }

  const parser = new SseParser((message) => {
    const event = parseRunEvent(message.data);
    if (event !== null) {
      onEvent(event);
    }
  });
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  for (;;) {
    let chunk: ReadableStreamReadResult<Uint8Array>;
    try {
      chunk = await reader.read();
    } catch (error) {
      if (signal.aborted) {
        throw error;
      }
      throw new ApiError(
        0,
        STREAM_INTERRUPTED,
        'The connection to the backend was lost while the run was in progress.',
      );
    }
    if (chunk.done) {
      return;
    }
    parser.push(decoder.decode(chunk.value, { stream: true }));
  }
}
