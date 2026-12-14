import { useMutation, useQueryClient } from '@tanstack/react-query';
import { chatSchema } from '../../../shared/api/contracts/chat-contracts';
import { taskKeys } from '../../../shared/api/queries/query-keys';
import { useTaskScope } from '../../../shared/api/scope/task-context';

export function useCreateDiscussion(title: string, select: (chatId: string) => void) {
  const scope = useTaskScope();
  const client = useQueryClient();
  return useMutation({
    mutationFn: () =>
      scope.request('/chats', chatSchema, { method: 'POST', body: JSON.stringify({ title }) }),
    onSuccess: async ({ id }) => {
      const list = { queryKey: taskKeys(scope.key).chats(), exact: true };
      // Invalidating an unresolved first read can reuse its pre-creation list.
      await client.cancelQueries(list);
      await client.invalidateQueries(list);
      select(id);
    },
  });
}
