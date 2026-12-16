import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { StrictMode, type ReactNode } from 'react';
import { afterAll, afterEach, beforeAll, expect, it, vi } from 'vitest';
import { ApiError } from '../../shared/api/errors/api-error';
import type { OperationView } from '../../shared/api/generated/types.gen';
import {
  publicationCommandSchema,
  publicationReceipt,
  PublicationPreflightError,
} from '../../shared/api/resources/publications';
import { defaultTaskId } from '../../shared/api/scope/task-address';
import { commandStore } from '../../shared/storage/command-store';
import { sessionStore } from '../../shared/storage/session-storage';
import { useArchitecturePublication } from './use-architecture-publication';

const command = {
  operation_id: '11111111-1111-4111-8111-111111111111',
  draft_version: 8,
  expected_head: 'a'.repeat(40),
  reason: 'Reviewed publication',
};
const receipt = {
  operation_id: command.operation_id,
  task_id: defaultTaskId,
  draft_version: 8,
  commit_sha: 'b'.repeat(40),
  tree_sha: 'c'.repeat(40),
  model_digest: 'd'.repeat(64),
};
const operation: OperationView = {
  operation_id: command.operation_id,
  task_id: defaultTaskId,
  draft_version: 8,
  expected_head: command.expected_head,
  stage: 'completed',
  outcome: 'succeeded',
  recovery_status: 'ready',
  inputs_ready: true,
  planned_sha: receipt.commit_sha,
  result: receipt,
  error: null,
  diagnostic: null,
  operation_url: '/operation',
};
const readOperation = vi.fn(() => HttpResponse.json(operation));
const server = setupServer(
  http.get('/api/tasks/:task/architecture/operations/:operation', readOperation),
);

beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterEach(() => {
  sessionStore.clear();
  readOperation.mockClear();
});
afterAll(() => server.close());

it('recovers every mounted publication interface when an operation read is shared', async () => {
  commandStore('repository:pending', publicationCommandSchema).save(command);
  commandStore('proposal:pending', publicationCommandSchema).save(command);
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  const validate = () => Promise.resolve();

  const hook = renderHook(
    () => ({
      repository: useArchitecturePublication({
        taskId: defaultTaskId,
        storageKey: 'repository',
        validate,
      }),
      proposal: useArchitecturePublication({
        taskId: defaultTaskId,
        storageKey: 'proposal',
        validate,
      }),
    }),
    {
      wrapper: ({ children }: { children: ReactNode }) => (
        <StrictMode>
          <QueryClientProvider client={client}>{children}</QueryClientProvider>
        </StrictMode>
      ),
    },
  );

  await waitFor(() => {
    expect(publicationReceipt(hook.result.current.repository.outcome)).toEqual(receipt);
    expect(publicationReceipt(hook.result.current.proposal.outcome)).toEqual(receipt);
  });
  expect(hook.result.current.repository.pending).toBeNull();
  expect(hook.result.current.proposal.pending).toBeNull();
  expect(readOperation).toHaveBeenCalledOnce();
});

it('applies each interface preflight even when another observer has already read the receipt', async () => {
  commandStore('repository:pending', publicationCommandSchema).save(command);
  commandStore('proposal:pending', publicationCommandSchema).save(command);
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  const mismatch = new PublicationPreflightError('Selected draft digest changed');

  const hook = renderHook(
    () => ({
      repository: useArchitecturePublication({
        taskId: defaultTaskId,
        storageKey: 'repository',
        validate: () => Promise.resolve(),
      }),
      proposal: useArchitecturePublication({
        taskId: defaultTaskId,
        storageKey: 'proposal',
        validate: () => Promise.reject(mismatch),
      }),
    }),
    {
      wrapper: ({ children }: { children: ReactNode }) => (
        <QueryClientProvider client={client}>{children}</QueryClientProvider>
      ),
    },
  );

  await waitFor(() =>
    expect(publicationReceipt(hook.result.current.repository.outcome)).toEqual(receipt),
  );
  await waitFor(() => expect(hook.result.current.proposal.operation.error).toBe(mismatch));
  expect(hook.result.current.proposal.pending).toEqual(command);
  expect(hook.result.current.proposal.outcome).toBeNull();
  expect(readOperation).toHaveBeenCalledOnce();
});

it('retains the publication after a failed draft read and recovers the same receipt', async () => {
  const store = commandStore('proposal:pending', publicationCommandSchema);
  store.save(command);
  const client = new QueryClient();
  const denied = new ApiError(403, null, 'Denied');
  const validate = vi.fn<() => Promise<void>>().mockRejectedValue(denied);
  const hook = renderHook(
    () => useArchitecturePublication({ taskId: defaultTaskId, storageKey: 'proposal', validate }),
    {
      wrapper: ({ children }: { children: ReactNode }) => (
        <QueryClientProvider client={client}>{children}</QueryClientProvider>
      ),
    },
  );
  await waitFor(() => expect(hook.result.current.operation.error).toBe(denied));
  const retry = () => hook.result.current.mutation.mutate({ command, recover: true });
  act(retry);
  await waitFor(() => expect(hook.result.current.mutation.error).toBe(denied));
  expect(store.read()).toEqual(command);
  expect(readOperation).not.toHaveBeenCalled();
  validate.mockResolvedValue(undefined);
  act(retry);
  await waitFor(() => expect(publicationReceipt(hook.result.current.outcome)).toEqual(receipt));
  expect(store.read()).toBeNull();
});
