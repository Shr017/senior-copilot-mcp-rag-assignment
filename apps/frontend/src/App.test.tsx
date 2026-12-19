import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import type { RunRecord } from './api/types';
import { App } from './App';
import * as acceptance from './test/fixtures/acceptanceRun';
import { CONVERSATION_ID } from './test/fixtures/builders';
import { documentSummaries, llmConfig, offlineConfig, servers } from './test/fixtures/catalog';
import * as scenarios from './test/fixtures/scenarios';
import {
  controlledStream,
  encodeSse,
  first,
  jsonResponse,
  streamResponse,
  stubBackend,
  type RouteHandler,
} from './test/helpers';

const baseRoutes: Record<string, RouteHandler> = {
  'GET /api/config': () => jsonResponse(offlineConfig),
  'GET /api/mcp/servers': () => jsonResponse({ servers }),
};

function startApp(routes: Record<string, RouteHandler> = {}) {
  const fetchStub = stubBackend({ ...baseRoutes, ...routes });
  render(<App />);
  return fetchStub;
}

function startAppWithHandle(routes: Record<string, RouteHandler> = {}) {
  stubBackend({ ...baseRoutes, ...routes });
  return render(<App />);
}

function bodyOfCall(fetchStub: ReturnType<typeof stubBackend>, route: string, index = 0): unknown {
  const [method, path] = route.split(' ');
  const calls = fetchStub.mock.calls.filter(
    ([input, init]) => input === path && (init?.method ?? 'GET') === method,
  );
  const body = calls[index]?.[1]?.body;
  return typeof body === 'string' ? JSON.parse(body) : undefined;
}

async function send(message: string): Promise<void> {
  await userEvent.type(screen.getByRole('textbox', { name: 'Request to the copilot' }), message);
  await userEvent.click(screen.getByRole('button', { name: 'Send' }));
}

function activeRegion(): string | undefined {
  return document.querySelector<HTMLElement>('.workspace__regions')?.dataset.activeRegion;
}

describe('the header', () => {
  it('names the product and shows the offline mode', async () => {
    startApp();

    expect(
      screen.getByRole('heading', { level: 1, name: 'Operations Copilot' }),
    ).toBeInTheDocument();
    expect(await screen.findByText('Offline mode')).toBeInTheDocument();
  });

  it('shows the model name when a language model is configured', async () => {
    startApp({ 'GET /api/config': () => jsonResponse(llmConfig) });

    expect(await screen.findByText('Model: gpt-4.1-mini')).toBeInTheDocument();
  });
});

describe('the colour theme', () => {
  function stubSystemTheme(dark: boolean): void {
    vi.stubGlobal(
      'matchMedia',
      vi.fn((query: string) => ({
        matches: dark && query === '(prefers-color-scheme: dark)',
        media: query,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      })),
    );
  }

  it('follows the operating system until the reader chooses', () => {
    stubSystemTheme(true);
    startApp();

    expect(screen.getByRole('button', { name: 'Switch to the light theme' })).toBeInTheDocument();
    expect(document.documentElement.dataset.theme).toBeUndefined();
  });

  it('follows a change of the system theme while no choice was made', () => {
    let dark = false;
    const listeners = new Set<() => void>();
    vi.stubGlobal(
      'matchMedia',
      vi.fn((query: string) => ({
        get matches() {
          return dark;
        },
        media: query,
        addEventListener: (_type: string, listener: () => void) => listeners.add(listener),
        removeEventListener: (_type: string, listener: () => void) => listeners.delete(listener),
      })),
    );
    const { unmount } = startAppWithHandle();

    expect(screen.getByRole('button', { name: 'Switch to the dark theme' })).toBeInTheDocument();

    act(() => {
      dark = true;
      listeners.forEach((listener) => listener());
    });

    expect(screen.getByRole('button', { name: 'Switch to the light theme' })).toBeInTheDocument();

    unmount();
    expect(listeners.size).toBe(0);
  });

  it('switches the theme and remembers the choice', async () => {
    startApp();

    await userEvent.click(screen.getByRole('button', { name: 'Switch to the dark theme' }));

    expect(document.documentElement.dataset.theme).toBe('dark');
    expect(window.localStorage.getItem('operations-copilot.theme')).toBe('dark');

    await userEvent.click(screen.getByRole('button', { name: 'Switch to the light theme' }));

    expect(document.documentElement.dataset.theme).toBe('light');
    expect(window.localStorage.getItem('operations-copilot.theme')).toBe('light');
    expect(screen.getByRole('button', { name: 'Switch to the dark theme' })).toBeInTheDocument();
  });

  it('starts in the theme chosen on an earlier visit, whatever the system prefers', () => {
    window.localStorage.setItem('operations-copilot.theme', 'light');
    stubSystemTheme(true);
    startApp();

    expect(document.documentElement.dataset.theme).toBe('light');
    expect(screen.getByRole('button', { name: 'Switch to the dark theme' })).toBeInTheDocument();
  });
});

describe('a chat turn', () => {
  it('offers the example requests and runs the chosen one', async () => {
    const fetchStub = startApp({
      'POST /api/chat': () => streamResponse([encodeSse(acceptance.events)]),
    });

    await userEvent.click(await screen.findByRole('button', { name: acceptance.MESSAGE }));

    expect(await screen.findByRole('article', { name: 'Answer' })).toHaveTextContent(
      'raised 47 high-severity alarms',
    );
    expect(bodyOfCall(fetchStub, 'POST /api/chat')).toEqual({ message: acceptance.MESSAGE });
    expect(screen.getByText('Completed in 1.18 s.')).toBeInTheDocument();
    expect(screen.getByRole('group', { name: 'Execution graph' })).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Retrieved passages (4)' })).toBeInTheDocument();
  });

  it('sends the conversation identifier with the next message', async () => {
    const fetchStub = startApp({
      'POST /api/chat': () => streamResponse([encodeSse(acceptance.events)]),
    });

    await send('First question');
    await screen.findByRole('article', { name: 'Answer' });
    await send('Second question');

    await waitFor(() =>
      expect(bodyOfCall(fetchStub, 'POST /api/chat', 1)).toEqual({
        message: 'Second question',
        conversation_id: CONVERSATION_ID,
      }),
    );
  });

  it('shows live progress while the events arrive', async () => {
    const stream = controlledStream();
    startApp({ 'POST /api/chat': () => stream.response });

    await send('Investigate');
    expect(await screen.findByText('Contacting the copilot')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Send' })).toBeDisabled();

    stream.push(acceptance.events.slice(0, 3));
    expect(await screen.findByText('Running the plan: 0 of 9 steps finished.')).toBeInTheDocument();
    expect(document.getElementById('step-asset')).toHaveTextContent('Running');

    stream.push(acceptance.events.slice(3));
    stream.close();
    expect(await screen.findByText('Completed in 1.18 s.')).toBeInTheDocument();
  });

  it('shows a clarification and sends a suggestion as the next message', async () => {
    let turn = 0;
    const fetchStub = startApp({
      'POST /api/chat': () => {
        turn += 1;
        return streamResponse([
          encodeSse(turn === 1 ? scenarios.clarificationEvents : acceptance.events),
        ]);
      },
    });

    await send('Investigate the pump.');
    expect(await screen.findByText('Which pump do you mean?')).toBeInTheDocument();
    await userEvent.click(
      await screen.findByRole('button', { name: 'Investigate Boiler Feed Pump 101' }),
    );

    await screen.findByRole('article', { name: 'Answer' });
    expect(bodyOfCall(fetchStub, 'POST /api/chat', 1)).toEqual({
      message: 'Investigate Boiler Feed Pump 101',
      conversation_id: CONVERSATION_ID,
    });
  });

  it('reports a stream that ends before the run does', async () => {
    startApp({
      'POST /api/chat': () => streamResponse([encodeSse(acceptance.events.slice(0, 5))]),
    });

    await send('Investigate');

    expect(
      await screen.findByText('The connection closed before the run finished.'),
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Send' })).toBeDisabled();
    expect(screen.getByRole('textbox', { name: 'Request to the copilot' })).toBeEnabled();
  });

  it('starts over with a new conversation', async () => {
    const fetchStub = startApp({
      'POST /api/chat': () => streamResponse([encodeSse(acceptance.events)]),
    });
    await send('First question');
    await screen.findByRole('article', { name: 'Answer' });

    await userEvent.click(screen.getByRole('button', { name: 'New conversation' }));

    expect(screen.queryByRole('article', { name: 'Answer' })).not.toBeInTheDocument();
    expect(screen.getByText('No run yet')).toBeInTheDocument();

    await send('Fresh start');
    await screen.findByRole('article', { name: 'Answer' });
    expect(bodyOfCall(fetchStub, 'POST /api/chat', 1)).toEqual({ message: 'Fresh start' });
  });
});

describe('citations', () => {
  async function startWithAnswer(): Promise<HTMLElement> {
    startApp({ 'POST /api/chat': () => streamResponse([encodeSse(acceptance.events)]) });
    await send('Investigate');
    return screen.findByRole('article', { name: 'Answer' });
  }

  it('highlights, reveals and focuses the passage of a document citation', async () => {
    const answer = await startWithAnswer();
    const scrollIntoView = vi.spyOn(Element.prototype, 'scrollIntoView');

    await userEvent.click(first(within(answer).getAllByRole('button', { name: /^Source D2:/ })));

    const passage = screen.getByRole('article', { name: /^Source D2:/ });
    expect(passage).toHaveClass('passage--highlighted');
    expect(passage).toHaveFocus();
    expect(scrollIntoView.mock.contexts.at(-1)).toBe(passage);
    expect(activeRegion()).toBe('evidence');
  });

  it('opens the step of a tool citation in the execution view', async () => {
    const answer = await startWithAnswer();

    await userEvent.click(first(within(answer).getAllByRole('button', { name: /^Source T5:/ })));

    const node = document.getElementById('step-correlation');
    expect(node).toHaveAttribute('aria-pressed', 'true');
    expect(node).toHaveFocus();
    expect(screen.getByRole('region', { name: 'Step correlation' })).toBeInTheDocument();
    expect(activeRegion()).toBe('execution');
  });

  it('follows a tool result listed in the evidence region to its step', async () => {
    await startWithAnswer();
    const tools = screen.getByRole('region', { name: 'Tool results (8)' });

    await userEvent.click(within(tools).getByRole('button', { name: /^Source T8:/ }));

    expect(document.getElementById('step-maintenance')).toHaveAttribute('aria-pressed', 'true');
    expect(activeRegion()).toBe('execution');
  });
});

describe('approval', () => {
  it('enables the decision when the run has finished, posts it, and shows the outcome', async () => {
    const stream = controlledStream();
    const fetchStub = startApp({
      'POST /api/chat': () => stream.response,
      [`POST /api/approvals/${scenarios.APPROVAL_ID}`]: () =>
        jsonResponse(scenarios.executedOutcome),
    });
    await send('Create a GitHub issue');

    stream.push(scenarios.approvalEvents);
    const approve = await screen.findByRole('button', { name: 'Approve' });
    expect(approve).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Reject' })).toBeDisabled();

    stream.push([scenarios.approvalRunCompleted]);
    stream.close();
    await waitFor(() => expect(approve).toBeEnabled());

    await userEvent.click(approve);

    expect(await screen.findByText('Executed')).toBeInTheDocument();
    expect(bodyOfCall(fetchStub, `POST /api/approvals/${scenarios.APPROVAL_ID}`)).toEqual({
      decision: 'approve',
    });
    expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument();
    expect(document.getElementById('step-create')).toHaveTextContent('Completed');
  });

  it('shows why a decision was refused, and that the request has since expired', async () => {
    startApp({
      'POST /api/chat': () =>
        streamResponse([encodeSse([...scenarios.approvalEvents, scenarios.approvalRunCompleted])]),
      [`POST /api/approvals/${scenarios.APPROVAL_ID}`]: () =>
        jsonResponse(
          {
            error: {
              code: 'CONFLICT',
              message: 'The approval cannot be decided: approval has expired.',
            },
          },
          409,
        ),
    });
    await send('Create a GitHub issue');

    const reject = await screen.findByRole('button', { name: 'Reject' });
    await waitFor(() => expect(reject).toBeEnabled());
    await userEvent.click(reject);

    expect(
      await screen.findByText(
        'The decision was not accepted: The approval cannot be decided: approval has expired.',
      ),
    ).toBeInTheDocument();
    expect(screen.getByText('Expired')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Reject' })).not.toBeInTheDocument();
  });
});

describe('an unreachable backend', () => {
  it('shows a banner and recovers on retry', async () => {
    let reachable = false;
    stubBackend({
      'GET /api/config': () =>
        reachable ? jsonResponse(offlineConfig) : Promise.reject(new TypeError('Failed to fetch')),
      'GET /api/mcp/servers': () => jsonResponse({ servers }),
    });
    render(<App />);

    const banner = (await screen.findByText('The copilot backend is not reachable.')).closest(
      '[role="alert"]',
    );
    expect(banner).toHaveTextContent('The copilot backend cannot be reached.');
    expect(screen.getByText('Mode unknown')).toBeInTheDocument();

    reachable = true;
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));

    expect(await screen.findByText('Offline mode')).toBeInTheDocument();
    expect(screen.queryByText('The copilot backend is not reachable.')).not.toBeInTheDocument();
  });

  it('reports a failed chat request in the turn and checks the backend again', async () => {
    const fetchStub = startApp();
    await screen.findByText('Offline mode');

    await send('Investigate');

    expect(await screen.findByText('The request did not complete')).toBeInTheDocument();
    expect(screen.getByText('The copilot backend cannot be reached.')).toBeInTheDocument();
    await waitFor(() =>
      expect(fetchStub.mock.calls.filter(([input]) => input === '/api/config')).toHaveLength(2),
    );
  });

  it('reports a connection lost in the middle of a run', async () => {
    const stream = controlledStream();
    startApp({ 'POST /api/chat': () => stream.response });
    await send('Investigate');

    stream.push(acceptance.events.slice(0, 3));
    await screen.findByText('Running the plan: 0 of 9 steps finished.');
    stream.fail();

    expect(
      await screen.findByText(
        'The connection to the backend was lost while the run was in progress.',
      ),
    ).toBeInTheDocument();
  });
});

describe('a stored conversation', () => {
  it('is restored after a reload', async () => {
    window.sessionStorage.setItem('operations-copilot.conversation-id', CONVERSATION_ID);
    const record: RunRecord = {
      run_id: 'run-stored',
      conversation_id: CONVERSATION_ID,
      request_id: 'req-1',
      trace_id: 'trace-1',
      message: 'Stored question',
      mode: 'offline',
      status: 'completed',
      created_at: '2026-07-01T08:00:00Z',
      duration_ms: 900,
      plan: acceptance.plan,
      steps: acceptance.steps,
      evidence: acceptance.evidence,
      answer: acceptance.answer,
      clarification: null,
      memory: null,
      error: null,
    };
    startApp({
      [`GET /api/conversations/${CONVERSATION_ID}`]: () =>
        jsonResponse({ conversation_id: CONVERSATION_ID, runs: [record], approvals: [] }),
    });

    const chat = screen.getByRole('region', { name: 'Chat' });
    expect(await within(chat).findByText('Stored question')).toBeInTheDocument();
    expect(screen.getByRole('article', { name: 'Answer' })).toBeInTheDocument();
    expect(screen.getByRole('group', { name: 'Execution graph' })).toBeInTheDocument();
  });

  it('is remembered when a run starts and forgotten on a new conversation', async () => {
    startApp({ 'POST /api/chat': () => streamResponse([encodeSse(acceptance.events)]) });

    await send('Investigate');
    await screen.findByRole('article', { name: 'Answer' });
    expect(window.sessionStorage.getItem('operations-copilot.conversation-id')).toBe(
      CONVERSATION_ID,
    );

    await userEvent.click(screen.getByRole('button', { name: 'New conversation' }));
    expect(window.sessionStorage.getItem('operations-copilot.conversation-id')).toBeNull();
  });

  it('forgets an identifier that the backend rejects', async () => {
    window.sessionStorage.setItem('operations-copilot.conversation-id', 'bad id');
    startApp({
      'GET /api/conversations/bad%20id': () =>
        jsonResponse({ error: { code: 'VALIDATION_ERROR', message: 'Invalid.' } }, 422),
    });

    await waitFor(() =>
      expect(window.sessionStorage.getItem('operations-copilot.conversation-id')).toBeNull(),
    );
  });
});

describe('views and regions', () => {
  it('switches between the regions of the investigation', async () => {
    startApp();
    const tabs = screen.getByRole('navigation', { name: 'Regions of the investigation' });

    expect(activeRegion()).toBe('chat');
    await userEvent.click(within(tabs).getByRole('button', { name: 'Evidence' }));

    expect(activeRegion()).toBe('evidence');
    expect(within(tabs).getByRole('button', { name: 'Evidence' })).toHaveAttribute(
      'aria-current',
      'true',
    );
  });

  it('shows the discovered servers and runs discovery again', async () => {
    const fetchStub = startApp({
      'POST /api/mcp/refresh': () => jsonResponse({ servers: servers.slice(0, 1) }),
    });

    await userEvent.click(screen.getByRole('button', { name: 'MCP tools' }));
    expect(await screen.findByRole('region', { name: /issue-tracker/ })).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Run discovery again' }));

    await waitFor(() =>
      expect(screen.queryByRole('region', { name: /issue-tracker/ })).not.toBeInTheDocument(),
    );
    expect(screen.getByRole('region', { name: /alarm-management/ })).toBeInTheDocument();
    expect(fetchStub.mock.calls.some(([input]) => input === '/api/mcp/refresh')).toBe(true);
  });

  it('shows the indexed documents', async () => {
    startApp({ 'GET /api/rag/documents': () => jsonResponse({ documents: documentSummaries }) });

    await userEvent.click(screen.getByRole('button', { name: 'Documents' }));

    expect(await screen.findByRole('table')).toHaveTextContent('VND-012');
    expect(screen.getByRole('button', { name: 'Documents' })).toHaveAttribute(
      'aria-current',
      'page',
    );
  });
});
