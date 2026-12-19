import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import type { ServerDescriptor } from '../../api/types';
import type { Resource } from '../../hooks/useResource';
import { servers } from '../../test/fixtures/catalog';
import { ToolsView } from './ToolsView';

function renderView(resource: Resource<ServerDescriptor[]>) {
  const handlers = { onRefresh: vi.fn(), onRetry: vi.fn() };
  render(<ToolsView servers={resource} {...handlers} />);
  return handlers;
}

describe('ToolsView', () => {
  it('shows every server with its status and protocol version', () => {
    renderView({ status: 'ready', data: servers });

    const alarm = screen.getByRole('region', { name: /alarm-management/ });
    expect(within(alarm).getByText('Available')).toBeInTheDocument();
    expect(within(alarm).getByText('2025-06-18')).toBeInTheDocument();
    expect(within(alarm).getByText('http://127.0.0.1:9000/mcp')).toBeInTheDocument();
    expect(within(alarm).getByText('1 tool')).toBeInTheDocument();
  });

  it('shows why a server is unavailable', () => {
    renderView({ status: 'ready', data: servers });

    const maintenance = screen.getByRole('region', { name: /maintenance-workorders/ });
    expect(within(maintenance).getByText('Unavailable')).toBeInTheDocument();
    expect(within(maintenance).getByText('Connection refused')).toBeInTheDocument();
    expect(
      within(maintenance).getByText('No tools are known for this server.'),
    ).toBeInTheDocument();
  });

  it('marks tools as read-only or write, and writes that need approval', () => {
    renderView({ status: 'ready', data: servers });

    const read = screen.getByText('get_alarm_summary').closest('li');
    const write = screen.getByText('create_issue').closest('li');

    expect(read).toHaveTextContent('Read-only');
    expect(read).not.toHaveTextContent('Requires approval');
    expect(read).toHaveTextContent('Count alarms in a period');
    expect(write).toHaveTextContent('Write');
    expect(write).toHaveTextContent('Requires approval');
  });

  it('tells a tool that stores a request apart from a write to plant data', () => {
    const [alarm] = servers;
    if (alarm === undefined || alarm.tools[0] === undefined) {
      throw new Error('The catalogue fixture has no alarm tool');
    }
    const registering = {
      ...alarm.tools[0],
      name: 'generate_kpi_calculation',
      read_only: false,
      requires_approval: false,
    };
    renderView({ status: 'ready', data: [{ ...alarm, tools: [registering] }] });

    const tool = screen.getByText('generate_kpi_calculation').closest('li');

    expect(tool).toHaveTextContent('Stores a request, not retried');
    expect(tool).not.toHaveTextContent('Read-only');
    expect(tool).not.toHaveTextContent('Requires approval');
  });

  it('opens the input and the output schema of a tool', async () => {
    renderView({ status: 'ready', data: servers });
    const tool = screen.getByText('get_alarm_summary').closest('li');
    if (tool === null) {
      throw new Error('The tool is not a list item');
    }

    await userEvent.click(within(tool).getByRole('button', { name: 'Input schema' }));
    expect(within(tool).getByText('time_range')).toBeInTheDocument();

    await userEvent.click(within(tool).getByRole('button', { name: 'Output schema' }));
    expect(within(tool).getByText('totals')).toBeInTheDocument();
  });

  it('runs discovery again on request', async () => {
    const { onRefresh } = renderView({ status: 'ready', data: servers });

    await userEvent.click(screen.getByRole('button', { name: 'Run discovery again' }));

    expect(onRefresh).toHaveBeenCalledOnce();
  });

  it('shows the loading state, with discovery disabled meanwhile', () => {
    renderView({ status: 'loading' });

    expect(screen.getByRole('status')).toHaveTextContent('Discovering tools');
    expect(screen.getByRole('button', { name: 'Run discovery again' })).toBeDisabled();
  });

  it('shows the error state with a retry', async () => {
    const { onRetry } = renderView({ status: 'error', message: 'The backend is down.' });

    expect(screen.getByRole('alert')).toHaveTextContent('The backend is down.');
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));

    expect(onRetry).toHaveBeenCalledOnce();
  });

  it('shows the empty state', () => {
    renderView({ status: 'ready', data: [] });

    expect(screen.getByText('No MCP server is configured')).toBeInTheDocument();
  });
});
