import { describe, expect, it } from 'vitest';
import { ApiError } from '../api/client';
import { reportedApprovalStatus } from './useCopilot';

describe('reportedApprovalStatus', () => {
  it('reads the state the backend named when it refused a decision', () => {
    const refused = new ApiError(409, 'CONFLICT', 'approval is already executed', {
      approval_status: 'executed',
    });

    expect(reportedApprovalStatus(refused)).toBe('executed');
  });

  it.each([
    ['a refusal without details', new ApiError(409, 'CONFLICT', 'refused')],
    ['details that are not an object', new ApiError(409, 'CONFLICT', 'refused', ['executed'])],
    [
      'a state the interface does not know',
      new ApiError(409, 'CONFLICT', 'refused', { approval_status: 'archived' }),
    ],
    ['a failure that is not an answer of the backend', new Error('offline')],
  ])('returns null for %s', (_case, error) => {
    expect(reportedApprovalStatus(error)).toBeNull();
  });
});
