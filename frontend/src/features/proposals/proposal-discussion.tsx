import { useQuery, type UseQueryResult } from '@tanstack/react-query';
import { useState } from 'react';
import { useSearchParams } from 'react-router';
import { z } from 'zod';
import { chatSchema } from '../../shared/api/contracts/chat-contracts';
import { discussionLabel } from '../../shared/api/resources/design-discussion';
import { useCreateDiscussion } from './hooks/use-create-discussion';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { chatListOptions } from '../../shared/api/queries/workspace-queries';
import { Button } from '../../shared/ui/button';
import { QueryError } from '../../shared/ui/feedback/query-error';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { ProposalForm } from './creation/proposal-form';
import type { DraftView } from '../../shared/api/resources/architecture-entry';
import { FirstLaunch, FirstDesignContext } from './first-launch';
import { launchLabel } from './launch-label';
function topic(draft: DraftView) {
  return (
    (draft.model?.objects.length ? 'Пересмотр схем · черновик №' : 'Первая схема · черновик №') +
    draft.version
  );
}
export function ProposalDiscussion({ initial }: { initial?: DraftView }) {
  const scope = useTaskScope();
  const [search, setSearch] = useSearchParams();
  const [chatId, setChatId] = useState(search.get('chat') ?? '');
  const chats = useQuery({
    ...chatListOptions(scope),
    retry: false,
  });
  const create = useCreateDiscussion(
    initial ? topic(initial) : 'Проектирование архитектуры',
    (id) => {
      setChatId(id);
      const next = new URLSearchParams(search);
      next.set('chat', id);
      void setSearch(next);
    },
    chatId,
  );
  if (initial)
    return <InitialDiscussion initial={initial} chats={chats} create={create} chatId={chatId} />;
  return (
    <section className="entry-panel">
      <h2>Подбор архитектурного решения</h2>
      <p>Для изменений существующей модели выберите, где сохранить обсуждение предложения.</p>
      <label>
        Обсуждение для предложения
        <select value={chatId} onChange={(event) => setChatId(event.target.value)}>
          <option value="">Выберите обсуждение</option>
          {chats.data
            ?.filter((chat) => chat.state === 'open')
            .map((chat) => (
              <option key={chat.id} value={chat.id}>
                {discussionLabel(chat, chats.data ?? [])}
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
function LaunchExplanation({ draft }: { draft: DraftView }) {
  const updating = Boolean(draft.model?.objects.length);
  return (
    <>
      <h2>{updating ? 'Пересмотр архитектуры' : 'Первая схема'}</h2>
      {updating ? (
        <p>
          ИИ сопоставит текущую модель с выбранными требованиями и предложит новый вариант целиком.
          Проверьте изменения до принятия. Предыдущие редакции и их схемы сохранятся.
        </p>
      ) : (
        <p>
          ИИ предложит компоненты, потоки данных и вызовы систем. Перед принятием вы сможете
          посмотреть схемы и попросить ИИ исправить решение.
        </p>
      )}
    </>
  );
}
function InitialDiscussion({
  initial,
  chats,
  create,
  chatId,
}: {
  initial: DraftView;
  chats: UseQueryResult<z.infer<typeof chatSchema>[]>;
  create: ReturnType<typeof useCreateDiscussion>;
  chatId: string;
}) {
  if (chats.isPending) return <p role="status">Проверяем историю задачи…</p>;
  if (chats.isError) return <QueryError error={chats.error} retry={() => void chats.refetch()} />;

  const available = chats.data.filter((chat) => chat.state === 'open' && !chat.discussion_kind);
  const selected =
    available.find((chat) => chat.id === chatId) ??
    available.find(
      (chat) => chat.title === topic(initial) || chat.title === 'Проектирование архитектуры',
    );
  return (
    <section className="entry-panel">
      <LaunchExplanation draft={initial} />
      {selected ? (
        <FirstLaunch
          draft={initial}
          chatId={selected.id}
          key={selected.id}
          launch={chatId === selected.id && create.data?.id === selected.id}
        />
      ) : (
        <>
          <FirstDesignContext draft={initial} />
          <p>Приложение создаст обсуждение для результата и отправит требования модели.</p>
          <Button disabled={create.isPending} onClick={() => create.mutate()}>
            {create.isPending ? 'Создаём обсуждение…' : launchLabel(initial)}
          </Button>
        </>
      )}
      {create.isError && <QueryError error={create.error} retry={() => create.mutate()} />}
    </section>
  );
}
