import { useLayoutEffect, useRef } from 'react';
import { useLocation } from 'react-router';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { chatSchema } from '../../../shared/api/contracts/chat-contracts';
import { taskKeys } from '../../../shared/api/queries/query-keys';
import { useTaskScope } from '../../../shared/api/scope/task-context';

export function useCreateDiscussion(
  title: string,
  select: (chatId: string) => void,
  selection: string,
) {
  const scope = useTaskScope();
  const client = useQueryClient();
  const location = useLocation();
  // Invalidate even when the user leaves and returns to the same selection.
  const generation = useRef(0);
  useLayoutEffect(
    () => () => {
      generation.current++;
    },
    [location, scope.taskId, selection],
  );

  return useMutation({
    onMutate: () => generation.current,
    mutationFn: () =>
      scope.request('/chats', chatSchema, { method: 'POST', body: JSON.stringify({ title }) }),
    onSuccess: async ({ id }, _variables, started) => {
      const list = { queryKey: taskKeys(scope.key).chats(), exact: true };
      // Invalidating an unresolved first read can reuse its pre-creation list.
      await client.cancelQueries(list);
      await client.invalidateQueries(list);
      if (started === generation.current) select(id);
    },
  });
}
