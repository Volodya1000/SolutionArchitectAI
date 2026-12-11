import { queryOptions } from '@tanstack/react-query';
import { z } from 'zod';
import { architectureDraft, proposalIndex } from './architecture-entry';
import { chatSchema } from './chat-contracts';
import { reconcileChats } from './chat-metadata';
import { architectureStatus } from './publications';
import { taskKeys } from './query-keys';
import { repositoryHistory } from './repository';
import type { TaskScope } from './task-context';

export function chatListOptions(scope: TaskScope) {
  return queryOptions({
    queryKey: taskKeys(scope.key).chats(),
    queryFn: () => scope.request('/chats', z.array(chatSchema)),
    structuralSharing: (current, incoming) =>
      reconcileChats(
        current as z.infer<typeof chatSchema>[] | undefined,
        incoming as z.infer<typeof chatSchema>[],
      ),
  });
}

export const repositoryHistoryOptions = (scope: TaskScope) =>
  queryOptions({
    queryKey: taskKeys(scope.key).repositoryHistory(),
    queryFn: () => repositoryHistory(scope.taskId),
    retry: false,
  });

export const architectureStatusOptions = (scope: readonly unknown[], taskId: string) =>
  queryOptions({
    queryKey: taskKeys(scope).architectureStatus(taskId),
    queryFn: () => architectureStatus(taskId),
    retry: false,
  });

export const architectureDraftOptions = (scope: readonly unknown[], taskId: string) =>
  queryOptions({
    queryKey: taskKeys(scope).architectureEntry(),
    queryFn: () => architectureDraft(taskId),
    retry: false,
  });

export const proposalIndexOptions = (scope: readonly unknown[], taskId: string) =>
  queryOptions({
    queryKey: taskKeys(scope).proposalIndex(),
    queryFn: () => proposalIndex(taskId),
    retry: false,
    refetchInterval: (query) =>
      query.state.data?.some((item) => item.status === 'running') ? 1000 : false,
  });
