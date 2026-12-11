import { expect, it } from 'vitest';
import { sameSourceAddress, sourceAddress } from './discussion-source-address';

it('recognizes the same immutable source regardless of query ordering', () => {
  expect(
    sameSourceAddress(
      sourceAddress('version-v1', 'fragment-r02', 'analysis-a'),
      '/documents?run=analysis-a&version=version-v1&fragment=fragment-r02',
    ),
  ).toBe(true);
});

it.each([
  '/documents?version=version-v2&fragment=fragment-r02&run=analysis-a',
  '/documents?version=version-v1&fragment=fragment-r03&run=analysis-a',
  '/documents?version=version-v1&fragment=fragment-r02&run=analysis-b',
  '/documents?version=version-v1&fragment=fragment-r02&run=analysis-a&decision=decision-a',
  '/tasks/other/documents?version=version-v1&fragment=fragment-r02&run=analysis-a',
])('preserves a genuinely different source or return context: %s', (other) => {
  expect(sameSourceAddress(sourceAddress('version-v1', 'fragment-r02', 'analysis-a'), other)).toBe(
    false,
  );
});
