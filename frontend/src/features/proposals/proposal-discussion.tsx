import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useSearchParams } from 'react-router';
import { z } from 'zod';
import { chatSchema } from '../../shared/api/contracts/chat-contracts';
import { taskKeys } from '../../shared/api/queries/query-keys';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { chatListOptions } from '../../shared/api/queries/workspace-queries';
import { Button } from '../../shared/ui/button';
import { QueryError } from '../../shared/ui/feedback/query-error';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { ProposalForm } from './creation/proposal-form';
export function ProposalDiscussion() {
  const scope = useTaskScope();
  const client = useQueryClient();
  const [search, setSearch] = useSearchParams();
  const [chatId, setChatId] = useState(search.get('chat') ?? '');
  const chats = useQuery({
    ...chatListOptions(scope),
    retry: false,
  });
  const create = useMutation({
    mutationFn: () =>
      scope.request('/chats', chatSchema, {
        method: 'POST',
        body: JSON.stringify({ title: 'Проектирование архитектуры' }),
      }),
    onSuccess: async (chat) => {
      setChatId(chat.id);
      const next = new URLSearchParams(search);
      next.set('chat', chat.id);
      void setSearch(next);
      await client.invalidateQueries({ queryKey: taskKeys(scope.key).chats() });
    },
  });
  return (
    <section className="entry-panel">
      <h2>Подбор архитектурного решения</h2>
      <p>
        Предложение закрепляется в обсуждении и в истории задачи. Выберите требование и вид, затем
        подтвердите основание.
      </p>
      <label>
        Обсуждение для предложения
        <select value={chatId} onChange={(event) => setChatId(event.target.value)}>
          <option value="">Выберите обсуждение</option>
          {chats.data?.map((chat) => (
            <option key={chat.id} value={chat.id}>
              {chat.title}
            </option>
          ))}
        </select>
      </label>
      <Button variant="outline" disabled={create.isPending} onClick={() => create.mutate()}>
        Новое обсуждение проектирования
      </Button>
      {chats.isError && (
        <QueryError
          error={chats.error}
          retry={() => {
            void chats.refetch();
          }}
        />
      )}
      {create.isError && <QueryError error={create.error} retry={() => create.mutate()} />}
      <SelectedDiscussion chatId={chatId} taskId={scope.taskId} chats={chats.data} />
    </section>
  );
}

function SelectedDiscussion({
  chatId,
  taskId,
  chats,
}: {
  chatId: string;
  taskId: string;
  chats: z.infer<typeof chatSchema>[] | undefined;
}) {
  if (!chatId || !chats) return null;
  const chat = chats.find((item) => item.id === chatId);
  if (!chat || chat.state !== 'open')
    return (
      <p className="notice">
        Выбранное обсуждение недоступно или завершено.{' '}
        <TaskLink to={`/chats/${chatId}`}>Открыть обсуждение и возобновить тему</TaskLink>
      </p>
    );
  return <ProposalForm key={chatId} taskId={taskId} chatId={chatId} />;
}
