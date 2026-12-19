import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { JsonView } from './JsonView';

const value = {
  name: 'Boiler Feed Pump 101',
  count: 47,
  active: true,
  owner: null,
  tags: [],
  limits: { pressure: { minimum: 2.5 } },
};

describe('JsonView', () => {
  it('shows scalars by their JSON spelling', () => {
    render(<JsonView value={value} label="Output" />);
    const tree = screen.getByRole('group', { name: 'Output' });

    expect(tree).toHaveTextContent('name: "Boiler Feed Pump 101"');
    expect(tree).toHaveTextContent('count: 47');
    expect(tree).toHaveTextContent('active: true');
    expect(tree).toHaveTextContent('owner: null');
    expect(tree).toHaveTextContent('tags: []');
  });

  it('opens the first two levels and collapses what lies deeper', async () => {
    render(<JsonView value={value} label="Output" />);

    const limits = screen.getByRole('button', { name: /limits:/ });
    const pressure = screen.getByRole('button', { name: /pressure:/ });

    expect(limits).toHaveAttribute('aria-expanded', 'true');
    expect(pressure).toHaveAttribute('aria-expanded', 'false');
    expect(pressure).toHaveTextContent('{ 1 key }');
    expect(screen.queryByText('minimum:')).not.toBeInTheDocument();

    await userEvent.click(pressure);

    expect(screen.getByRole('group', { name: 'Output' })).toHaveTextContent('minimum: 2.5');
  });

  it('collapses a container when its toggle is activated', async () => {
    render(<JsonView value={[1, 2, 3]} label="Items" />);
    const toggle = screen.getByRole('button');

    await userEvent.click(toggle);

    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(toggle).toHaveTextContent('[ 3 items ]');
  });

  it('renders markup in a string as text', () => {
    const { container } = render(<JsonView value="<b>bold</b>" label="Text" />);

    expect(container.querySelector('b')).toBeNull();
    expect(screen.getByText('"<b>bold</b>"')).toBeInTheDocument();
  });
});
