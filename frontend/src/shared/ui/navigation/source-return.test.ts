import { expect, it } from 'vitest';
import { sessionStore } from '../../storage/session-storage';
import { isRegisterReturn, readSourceReturn, registerReturnAddress } from './source-return-state';

it.each([
  ['https://example.com/requirements', false],
  ['//example.com/requirements', false],
  ['//[invalid', false],
  ['/tasks/other/requirements?run=secret', false],
  ['/tasks/current/documents', false],
  ['/tasks/current/requirements?run=previous&q=24', true],
])('checks the exact task register for return address %s', (address, allowed) => {
  expect(isRegisterReturn(address, '/tasks/current/requirements')).toBe(allowed);
});

it('pins the originating analysis and clicked row while preserving explicit filters', () => {
  expect(
    registerReturnAddress(
      '/tasks/current/requirements',
      '?q=reports&category=all&requirement=earlier',
      'old-run',
      'clicked',
    ),
  ).toBe('/tasks/current/requirements?q=reports&category=all&requirement=clicked&run=old-run');
  expect(registerReturnAddress('/tasks/current/requirements', '', 'old-run', 'clicked')).toBe(
    '/tasks/current/requirements?category=all&run=old-run&requirement=clicked',
  );
});

it('ignores damaged position storage and never uses another task position', () => {
  sessionStore.set('source-return:/tasks/current/requirements?run=old', '{broken');
  sessionStore.set(
    'source-return:/tasks/other/requirements?run=old',
    JSON.stringify({
      id: 'other',
      label: 'Private requirement',
      top: 100,
      left: 40,
      contentTop: 20,
    }),
  );
  expect(readSourceReturn('/tasks/current/requirements?run=old')).toBeNull();
  expect(readSourceReturn('/tasks/current/requirements?run=new')).toBeNull();
});
