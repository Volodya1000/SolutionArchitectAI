import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, expect, it, vi } from 'vitest';
import { z } from 'zod';
import { ApiError } from '../api/errors/api-error';
import { commandOutcomeUnknown } from '../api/errors/command-errors';
import { commandStore } from '../storage/command-store';
import { sessionStore } from '../storage/session-storage';
import { useCommandMutation } from './use-command-mutation';

const schema = z.object({ operation_id: z.string(), text: z.string() });
const original = { operation_id: 'original', text: 'Reviewed text' };
const newer = { operation_id: 'newer', text: 'Another request' };

afterEach(() => sessionStore.clear());

function showCommand(execute: (command: z.infer<typeof schema>) => Promise<string>) {
  const client = new QueryClient();
  return renderHook(
    () =>
      useCommandMutation({
        key: 'saved-command',
        schema,
        execute,
        outcomeUnknown: commandOutcomeUnknown,
        onSuccess: vi.fn(),
      }),
    {
      wrapper: ({ children }: { children: ReactNode }) => (
        <QueryClientProvider client={client}>{children}</QueryClientProvider>
      ),
    },
  );
}

it('retries the original payload after an uncertain response even if the caller supplies a new command', async () => {
  const execute = vi
    .fn<(command: z.infer<typeof schema>) => Promise<string>>()
    .mockRejectedValueOnce(new Error('Connection lost'))
    .mockResolvedValue('saved');
  const hook = showCommand(execute);

  await act(async () => {
    await expect(hook.result.current.mutation.mutateAsync(original)).rejects.toThrow(
      'Connection lost',
    );
  });
  expect(hook.result.current.pending).toEqual(original);
  await act(async () => {
    await hook.result.current.mutation.mutateAsync(newer);
  });

  expect(execute.mock.calls).toEqual([[original], [original]]);
  expect(hook.result.current.pending).toBeNull();
});

it('allows a new command after a definitive conflict', async () => {
  const execute = vi
    .fn<(command: z.infer<typeof schema>) => Promise<string>>()
    .mockRejectedValueOnce(new ApiError(409, 'conflict', 'Review changed'))
    .mockResolvedValue('saved');
  const hook = showCommand(execute);

  await act(async () => {
    await expect(hook.result.current.mutation.mutateAsync(original)).rejects.toThrow(
      'Review changed',
    );
  });
  expect(hook.result.current.pending).toBeNull();
  await act(async () => {
    await hook.result.current.mutation.mutateAsync(newer);
  });

  expect(execute.mock.calls).toEqual([[original], [newer]]);
});

it('keeps a newer saved operation when an older request finishes late', async () => {
  let complete: (value: string) => void = () => {};
  const response = new Promise<string>((resolve) => {
    complete = resolve;
  });
  const execute = vi.fn().mockReturnValue(response);
  const hook = showCommand(execute);
  act(() => hook.result.current.mutation.mutate(original));
  await waitFor(() => expect(execute).toHaveBeenCalledOnce());

  act(() => commandStore('saved-command', schema).save(newer));
  await act(async () => {
    complete('saved');
    await response;
  });
  await waitFor(() => expect(hook.result.current.mutation.isSuccess).toBe(true));

  expect(hook.result.current.pending).toEqual(newer);
});
