import { expect, it } from 'vitest';
import { ApiError } from './api-error';
import { commandOutcomeUnknown } from './command-errors';
import { publicationUnknown, PublicationPreflightError } from '../resources/publications';

it.each([400, 403, 404, 409, 422, 499])('treats HTTP %s as a known command rejection', (status) => {
  expect(commandOutcomeUnknown(new ApiError(status, null, 'Rejected'))).toBe(false);
});

it.each([
  new Error('Network failure'),
  new DOMException('Cancelled', 'AbortError'),
  new ApiError(500, null, 'Server failure'),
  new ApiError(503, null, 'Unavailable'),
])('keeps an unconfirmed command for replay: %s', (error) => {
  expect(commandOutcomeUnknown(error)).toBe(true);
  expect(publicationUnknown(error)).toBe(true);
});

it('does not preserve a publication that failed before sending', () => {
  expect(publicationUnknown(new PublicationPreflightError('Draft changed'))).toBe(false);
});
