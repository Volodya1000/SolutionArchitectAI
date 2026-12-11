import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, expect, it, vi } from 'vitest';
import { taskKeys } from '../../../shared/api/queries/query-keys';
import {
  proposalFixture,
  proposalProgressFixture,
} from '../../../shared/api/resources/proposal-test-fixtures';
import { createTaskScope, TaskContext } from '../../../shared/api/scope/task-context';
import { sessionStore } from '../../../shared/storage/session-storage';
import { useProposalDecision } from './use-proposal-command';

const server = setupServer();
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterAll(() => server.close());
afterEach(() => {
  server.resetHandlers();
  sessionStore.clear();
});

it.each(['accept', 'reject'] as const)(
  'refreshes the current draft once after %s and leaves other tasks and history intact',
  async (action) => {
    const scope = createTaskScope('task-a');
    const other = createTaskScope('task-b');
    const readCurrent = vi.fn<() => Promise<number>>().mockResolvedValue(7);
    const readOther = vi.fn<() => Promise<number>>().mockResolvedValue(20);
    const readHistorical = vi.fn<() => Promise<string>>().mockResolvedValue('saved model v3');
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false, staleTime: Infinity } },
    });
    const historicalKey = [
      ...scope.key,
      'repository-snapshot',
      { kind: 'history', history_id: 'v3' },
    ];
    server.use(
      http.post('/api/tasks/task-a/proposals/:id/:action', () =>
        HttpResponse.json({
          ...proposalFixture,
          status: action === 'accept' ? 'accepted' : 'rejected',
        }),
      ),
    );
    const { result, unmount } = renderHook(
      () => ({
        current: useQuery({
          queryKey: taskKeys(scope.key).architectureEntry(),
          queryFn: readCurrent,
        }),
        other: useQuery({ queryKey: taskKeys(other.key).architectureEntry(), queryFn: readOther }),
        historical: useQuery({ queryKey: historicalKey, queryFn: readHistorical }),
        decision: useProposalDecision(proposalProgressFixture(), scope.taskId),
      }),
      {
        wrapper: ({ children }) => (
          <QueryClientProvider client={client}>
            <TaskContext.Provider value={scope}>{children}</TaskContext.Provider>
          </QueryClientProvider>
        ),
      },
    );
    await waitFor(() => {
      expect(result.current.current.data).toBe(7);
      expect(result.current.other.data).toBe(20);
      expect(result.current.historical.data).toBe('saved model v3');
    });
    readCurrent.mockResolvedValue(8);

    await act(() =>
      result.current.decision.mutation.mutateAsync({
        action,
        command: {
          operation_id: crypto.randomUUID(),
          expected_version: 7,
          expected_review_digest: null,
          reason: null,
        },
      }),
    );

    await waitFor(() => expect(result.current.current.data).toBe(8));
    expect(readCurrent).toHaveBeenCalledTimes(2);
    expect(readOther).toHaveBeenCalledTimes(1);
    expect(readHistorical).toHaveBeenCalledTimes(1);
    expect(result.current.other.data).toBe(20);
    expect(result.current.historical.data).toBe('saved model v3');
    unmount();
    client.clear();
  },
);
