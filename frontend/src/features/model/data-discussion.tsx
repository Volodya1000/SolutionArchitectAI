import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus } from 'lucide-react';
import { useState } from 'react';
import { chatSchema } from '../../shared/api/contracts/chat-contracts';
import type { DiagramSource } from '../../shared/api/resources/diagrams';
import { taskKeys } from '../../shared/api/queries/query-keys';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { chatListOptions } from '../../shared/api/queries/workspace-queries';
import { Button } from '../../shared/ui/button';
import { QueryError } from '../../shared/ui/feedback/query-error';
import { DiscussButton } from '../clarifications';
import { ProposalForm } from '../proposals';

export type DataChangeContext = {
  subjectId: string;
  source: DiagramSource;
  targetId?: string;
  name: string;
  request: string;
  viewId: string;
  version?: number;
  designScope?: 'data_flows' | 'interactions';
};

function useDataDiscussion(context: DataChangeContext) {
  const scope = useTaskScope();
  const client = useQueryClient();
  const create = useMutation({
    mutationFn: () =>
      scope.request('/chats', chatSchema, {
        method: 'POST',
        body: JSON.stringify({ title: context.name.slice(0, 160) }),
      }),
    onSuccess: () => client.invalidateQueries({ queryKey: taskKeys(scope.key).chats() }),
  });
  return { scope, create };
}

export function DataDiscussButton({ context }: { context: DataChangeContext }) {
  return (
    <DiscussButton
      subject={{
        kind: 'model_data',
        source: context.source,
        subject_id: context.subjectId,
        view_id: context.viewId,
        design_scope: context.designScope ?? 'data_flows',
      }}
    />
  );
}

export function DataProposal({ context }: { context: DataChangeContext }) {
  const { scope, create } = useDataDiscussion(context);
  const [chatId, setChatId] = useState('');
  const chats = useQuery({
    ...chatListOptions(scope),
    retry: false,
  });
  const newChat = () => create.mutate(undefined, { onSuccess: (chat) => setChatId(chat.id) });
  return (
    <section
      className="data-proposal"
      aria-label={
        context.designScope === 'interactions'
          ? 'Изменение взаимодействий'
          : 'Изменение данных и потоков'
      }
    >
      <h3>Предложить изменение</h3>
      <p>
        Сначала рассмотрите основание, альтернативу и сравнение. Принятие создаёт следующую редакцию
        черновика. Публикация выполняется отдельно.
      </p>
      <label>
        Обсуждение для предложения
        <select value={chatId} onChange={(event) => setChatId(event.target.value)}>
          <option value="">Выберите обсуждение</option>
          {chats.data
            ?.filter((chat) => chat.state === 'open')
            .map((chat) => (
              <option key={chat.id} value={chat.id}>
                {chat.title}
              </option>
            ))}
          {create.data && !chats.data?.some((chat) => chat.id === create.data.id) && (
            <option value={create.data.id}>{create.data.title}</option>
          )}
        </select>
      </label>
      <Button variant="outline" disabled={create.isPending} onClick={() => void newChat()}>
        <Plus size={16} aria-hidden="true" /> Новое обсуждение
      </Button>
      {chats.isError && <QueryError error={chats.error} retry={() => void chats.refetch()} />}
      {create.isError && <QueryError error={create.error} retry={() => void newChat()} />}
      {chatId && (
        <ProposalForm
          key={`${chatId}:${context.subjectId}`}
          taskId={scope.taskId}
          chatId={chatId}
          context={{ ...context, designScope: context.designScope ?? 'data_flows' }}
        />
      )}
    </section>
  );
}
