import { expect, it } from 'vitest';
import { ApiError } from '../errors/api-error';
import { retryDefinitelyRejected } from './extraction-retry';

it.each([
  [409, 'source_changed', true],
  [409, 'permission_denied', false],
  [409, 'unknown_conflict', false],
  [400, 'source_changed', false],
  [503, 'source_changed', false],
] as const)('classifies whether %i / %s ends the pending retry', (status, code, rejected) => {
  expect(retryDefinitelyRejected(new ApiError(status, code, ''))).toBe(rejected);
});

it('does not discard the pending operation for a non-API failure', () => {
  expect(retryDefinitelyRejected({ status: 409, code: 'source_changed' })).toBe(false);
});
