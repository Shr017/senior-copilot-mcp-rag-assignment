// HTTP client of the copilot backend. Every request goes through
// `sendRequest`, which turns an unreachable backend and every non-2xx answer
// into one error type, so views handle failures in one way.

import { isRecord } from '../lib/guards';
import type {
  AppConfig,
  ApprovalDecision,
  ApprovalOutcome,
  ConversationResponse,
  DocumentSummary,
  DocumentsResponse,
  ServerDescriptor,
  ServersResponse,
} from './types';

const BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/+$/, '');
const JSON_TYPE = 'application/json';

export const NETWORK_ERROR = 'NETWORK_ERROR';
export const HTTP_ERROR = 'HTTP_ERROR';

/** A failed request. `status` is 0 when no response was received at all. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;

  constructor(status: number, code: string, message: string, details: unknown = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

/** Return the text to show a user for any thrown value. */
export function describeError(error: unknown): string {
  return error instanceof Error ? error.message : 'An unexpected error occurred.';
}

async function toApiError(response: Response): Promise<ApiError> {
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    // The body is not JSON, for example the error page of a proxy.
  }
  if (isRecord(body) && isRecord(body.error)) {
    const { code, message, details } = body.error;
    if (typeof code === 'string' && typeof message === 'string') {
      return new ApiError(response.status, code, message, details);
    }
  }
  return new ApiError(
    response.status,
    HTTP_ERROR,
    `The backend answered with status ${response.status}.`,
  );
}

/**
 * Send a request and return the response when its status is 2xx.
 *
 * Throws ApiError otherwise. An aborted request rejects with the browser's
 * AbortError unchanged, so callers can tell a cancellation from a failure.
 */
export async function sendRequest(path: string, init: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`${BASE_URL}${path}`, init);
  } catch (error) {
    if (init.signal?.aborted === true) {
      throw error;
    }
    throw new ApiError(0, NETWORK_ERROR, 'The copilot backend cannot be reached.');
  }
  if (!response.ok) {
    throw await toApiError(response);
  }
  return response;
}

async function getJson<T>(path: string, signal: AbortSignal): Promise<T> {
  const response = await sendRequest(path, { headers: { Accept: JSON_TYPE }, signal });
  return (await response.json()) as T;
}

async function postJson<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  const response = await sendRequest(path, {
    method: 'POST',
    headers: { Accept: JSON_TYPE, 'Content-Type': JSON_TYPE },
    body: JSON.stringify(body),
    signal,
  });
  return (await response.json()) as T;
}

export function fetchConfig(signal: AbortSignal): Promise<AppConfig> {
  return getJson<AppConfig>('/api/config', signal);
}

export async function fetchServers(signal: AbortSignal): Promise<ServerDescriptor[]> {
  const response = await getJson<ServersResponse>('/api/mcp/servers', signal);
  return response.servers;
}

/** Ask the backend to run MCP discovery again and return the new result. */
export async function refreshServers(signal: AbortSignal): Promise<ServerDescriptor[]> {
  const response = await postJson<ServersResponse>('/api/mcp/refresh', {}, signal);
  return response.servers;
}

export async function fetchDocuments(signal: AbortSignal): Promise<DocumentSummary[]> {
  const response = await getJson<DocumentsResponse>('/api/rag/documents', signal);
  return response.documents;
}

export function fetchConversation(
  conversationId: string,
  signal: AbortSignal,
): Promise<ConversationResponse> {
  return getJson<ConversationResponse>(
    `/api/conversations/${encodeURIComponent(conversationId)}`,
    signal,
  );
}

export function postApprovalDecision(
  approvalId: string,
  decision: ApprovalDecision,
): Promise<ApprovalOutcome> {
  return postJson<ApprovalOutcome>(`/api/approvals/${encodeURIComponent(approvalId)}`, {
    decision,
  });
}
