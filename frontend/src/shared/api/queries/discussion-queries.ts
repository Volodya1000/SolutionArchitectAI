import { queryOptions } from '@tanstack/react-query';
import { discussionsApi } from '../resources/discussions';
import type { TaskScope } from '../scope/task-context';
import { taskKeys } from './query-keys';

export const discussionOptions = (scope: TaskScope, chatId: string) =>
  queryOptions({
    queryKey: taskKeys(scope.key).discussion(chatId),
    queryFn: () => discussionsApi(scope).readDiscussion(chatId),
    retry: false,
  });
