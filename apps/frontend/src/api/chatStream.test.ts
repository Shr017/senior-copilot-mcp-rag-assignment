import { describe, expect, it } from 'vitest';
import { events } from '../test/fixtures/acceptanceRun';
import { encodeSse, jsonResponse, streamResponse, stubBackend } from '../test/helpers';
import { STREAM_INTERRUPTED, streamChat } from './chatStream';
import { ApiError } from './client';
import type { RunEvent } from './events';

const signal = new AbortController().signal;

async function collect(response: Response): Promise<RunEvent[]> {
  stubBackend({ 'POST /api/chat': () => response });
  const received: RunEvent[] = [];
  await streamChat({ message: 'hello' }, (event) => received.push(event), signal);
  return received;
}

describe('streamChat', () => {
  it('delivers every event of the stream in order', async () => {
    expect(await collect(streamResponse([encodeSse(events)]))).toEqual(events);
  });

  it('reassembles events that arrive in small chunks', async () => {
    const text = encodeSse(events);
    const chunks: string[] = [];
    for (let start = 0; start < text.length; start += 37) {
      chunks.push(text.slice(start, start + 37));
    }

    expect(await collect(streamResponse(chunks))).toEqual(events);
  });

  it('skips messages that are not run events', async () => {
    const [first] = events;
    const text = `: connected\n\ndata: not json\n\n${encodeSse(events.slice(0, 1))}`;

    expect(await collect(streamResponse([text]))).toEqual([first]);
  });

  it('sends the message and the conversation identifier as JSON', async () => {
    const fetchStub = stubBackend({ 'POST /api/chat': () => streamResponse([]) });

    await streamChat({ message: 'next', conversation_id: 'conv-1' }, () => undefined, signal);

    expect(fetchStub.mock.calls[0]?.[1]).toMatchObject({
      method: 'POST',
      body: JSON.stringify({ message: 'next', conversation_id: 'conv-1' }),
    });
  });

  it('rejects with the error of the backend when the request is refused', async () => {
    const refused = jsonResponse(
      { error: { code: 'VALIDATION_ERROR', message: 'The request is invalid.' } },
      422,
    );

    await expect(collect(refused)).rejects.toMatchObject({
      status: 422,
      code: 'VALIDATION_ERROR',
    });
  });

  it('rejects when the response has no body to read', async () => {
    await expect(collect(new Response(null))).rejects.toBeInstanceOf(ApiError);
  });

  it('reports a connection that is lost while the run is in progress', async () => {
    const body = new ReadableStream<Uint8Array>({
      pull(controller) {
        controller.error(new TypeError('network error'));
      },
    });

    await expect(collect(new Response(body))).rejects.toMatchObject({
      status: 0,
      code: STREAM_INTERRUPTED,
    });
  });
});
