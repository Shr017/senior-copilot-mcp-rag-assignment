import { describe, expect, it } from 'vitest';
import { servers } from '../test/fixtures/catalog';
import { findTool } from './tools';

describe('findTool', () => {
  it('finds a tool by server and name', () => {
    expect(findTool(servers, 'issue-tracker', 'create_issue')?.requires_approval).toBe(true);
  });

  it('returns null for an unknown server or tool', () => {
    expect(findTool(servers, 'issue-tracker', 'missing')).toBeNull();
    expect(findTool(servers, 'missing', 'create_issue')).toBeNull();
  });
});
