import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { alarmSummaryTool } from '../../test/fixtures/catalog';
import { SchemaView } from './SchemaView';

function renderInputSchema() {
  render(<SchemaView schema={alarmSummaryTool.input_schema} label="Input schema" />);
}

function propertyRow(name: string): HTMLElement {
  const row = screen.getByText(name).closest('li');
  if (row === null) {
    throw new Error(`No row for property ${name}`);
  }
  return row;
}

describe('SchemaView', () => {
  it('lists each property with its type and whether it is required', () => {
    renderInputSchema();

    expect(propertyRow('time_range')).toHaveTextContent('object');
    expect(propertyRow('time_range')).toHaveTextContent('required');
    expect(propertyRow('asset_ids')).toHaveTextContent('string[] | null');
    expect(propertyRow('asset_ids')).toHaveTextContent('optional');
    expect(propertyRow('asset_ids')).toHaveTextContent('Restrict the summary to these assets.');
  });

  it('shows the constraints of a property', () => {
    renderInputSchema();

    expect(propertyRow('limit')).toHaveTextContent('default: 20, minimum: 1, maximum: 100');
  });

  it('opens a nested object in place', async () => {
    renderInputSchema();
    const row = propertyRow('time_range');
    const toggle = within(row).getByRole('button', { name: '2 nested fields' });

    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByText('start_time')).not.toBeInTheDocument();

    await userEvent.click(toggle);

    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    expect(propertyRow('start_time')).toHaveTextContent('format: "date-time"');
  });

  it('offers the raw JSON Schema, collapsed until asked for', async () => {
    renderInputSchema();

    expect(screen.queryByRole('group', { name: 'Input schema' })).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Raw JSON Schema' }));

    expect(screen.getByRole('group', { name: 'Input schema' })).toHaveTextContent('$defs');
  });

  it('says when a tool advertises no schema or no properties', () => {
    const { rerender } = render(<SchemaView schema={null} label="Output schema" />);
    expect(screen.getByText('The server advertises no schema.')).toBeInTheDocument();

    rerender(<SchemaView schema={{ type: 'object' }} label="Output schema" />);
    expect(screen.getByText('The schema declares no properties.')).toBeInTheDocument();
  });
});
