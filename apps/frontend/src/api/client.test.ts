import { describe, expect, it } from 'vitest';
import { documentSummaries, offlineConfig, servers } from '../test/fixtures/catalog';
import { executedOutcome } from '../test/fixtures/scenarios';
import { jsonResponse, stubBackend } from '../test/helpers';
import {
  ApiError,
  describeError,
  fetchConfig,
  fetchConversation,
  fetchDocuments,
  fetchServers,
  HTTP_ERROR,
  NETWORK_ERROR,
  postApprovalDecision,
  refreshServers,
} from './client';

const signal = new AbortController().signal;

async function failureOf(promise: Promise<unknown>): Promise<unknown> {
  try {
    await promise;
  } catch (error) {
    return error;
  }
  throw new Error('The request was expected to fail');
}

describe('API client', () => {
  it('returns the body of a successful request', async () => {
    stubBackend({ 'GET /api/config': () => jsonResponse(offlineConfig) });

    await expect(fetchConfig(signal)).resolves.toEqual(offlineConfig);
  });

  it('unwraps the server and document lists', async () => {
    stubBackend({
      'GET /api/mcp/servers': () => jsonResponse({ servers }),
      'POST /api/mcp/refresh': () => jsonResponse({ servers: servers.slice(0, 1) }),
      'GET /api/rag/documents': () => jsonResponse({ documents: documentSummaries }),
    });

    await expect(fetchServers(signal)).resolves.toEqual(servers);
    await expect(refreshServers(signal)).resolves.toHaveLength(1);
    await expect(fetchDocuments(signal)).resolves.toEqual(documentSummaries);
  });

  it('turns the error envelope of the backend into an ApiError', async () => {
    stubBackend({
      'GET /api/config': () =>
        jsonResponse(
          { error: { code: 'CONFLICT', message: 'Already decided.', details: { status: 'x' } } },
          409,
        ),
    });

    const error = await failureOf(fetchConfig(signal));

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 409,
      code: 'CONFLICT',
      message: 'Already decided.',
      details: { status: 'x' },
    });
  });

  it('reports the status when an error response is not the JSON envelope', async () => {
    stubBackend({
      'GET /api/config': () => new Response('<html>Bad Gateway</html>', { status: 502 }),
      'GET /api/rag/documents': () => jsonResponse({ detail: 'other shape' }, 500),
    });

    expect(await failureOf(fetchConfig(signal))).toMatchObject({
      status: 502,
      code: HTTP_ERROR,
      message: 'The backend answered with status 502.',
    });
    expect(await failureOf(fetchDocuments(signal))).toMatchObject({
      status: 500,
      code: HTTP_ERROR,
    });
  });

  it('reports an unreachable backend as a network error with status 0', async () => {
    stubBackend({});

    expect(await failureOf(fetchConfig(signal))).toMatchObject({
      status: 0,
      code: NETWORK_ERROR,
      message: 'The copilot backend cannot be reached.',
    });
  });

  it('passes the rejection of an aborted request through unchanged', async () => {
    const abortError = new DOMException('Aborted', 'AbortError');
    stubBackend({ 'GET /api/config': () => Promise.reject(abortError) });
    const controller = new AbortController();
    controller.abort();

    expect(await failureOf(fetchConfig(controller.signal))).toBe(abortError);
  });

  it('posts an approval decision to the approval, with the identifier encoded', async () => {
    const fetchStub = stubBackend({
      'POST /api/approvals/apr%2F1': () => jsonResponse(executedOutcome),
    });

    await expect(postApprovalDecision('apr/1', 'approve')).resolves.toEqual(executedOutcome);
    expect(fetchStub.mock.calls[0]?.[1]).toMatchObject({
      method: 'POST',
      body: JSON.stringify({ decision: 'approve' }),
    });
  });

  it('requests a conversation by its identifier', async () => {
    const conversation = { conversation_id: 'conv-1', runs: [], approvals: [] };
    stubBackend({ 'GET /api/conversations/conv-1': () => jsonResponse(conversation) });

    await expect(fetchConversation('conv-1', signal)).resolves.toEqual(conversation);
  });
});

describe('describeError', () => {
  it('uses the message of an error and a general text for anything else', () => {
    expect(describeError(new ApiError(404, 'NOT_FOUND', 'No such run.'))).toBe('No such run.');
    expect(describeError('boom')).toBe('An unexpected error occurred.');
  });
});
