import { useMutation, useQuery, useQueryClient, type UseQueryResult } from '@tanstack/react-query';
import { useState } from 'react';
import { useParams, useSearchParams } from 'react-router';
import { z } from 'zod';
import { ProposalCard, ProposalForm } from '../chat';
import {
  architectureDraft,
  entryError,
  proposalIndex,
  type DraftView,
  type ProposalIndexItem,
} from '../../shared/api/architecture-entry';
import { chatSchema } from '../../shared/api/client';
import { useTaskScope } from '../../shared/api/task-context';
import { Button } from '../../shared/ui/button';
import { QueryError } from '../../shared/ui/query-error';
import { TaskLink } from '../../shared/ui/task-link';
import { AnalysisBasis } from './analysis-basis';
import { CatalogImport } from './catalog-import';
import { useEntryCommand } from './use-entry-command';
import './styles.css';

export function Proposals() {
  const { taskId, key } = useTaskScope();
  const { proposalId } = useParams();
  const index = useQuery({
    queryKey: [...key, 'proposal-index'],
    queryFn: () => proposalIndex(taskId),
    retry: false,
    refetchInterval: (query) =>
      query.state.data?.some((item) => item.status === 'running') ? 1000 : false,
  });
  return (
    <section className="workspace-content proposals-page" aria-labelledby="proposals-title">
      <div className="proposals-heading">
        <div>
          <p className="eyebrow">Архитектура</p>
          <h1 id="proposals-title">Предложения</h1>
          <p>Основание, варианты решений и изменения текущего черновика.</p>
        </div>
        <Button
          variant="outline"
          onClick={() => {
            void index.refetch();
          }}
        >
          Обновить список
        </Button>
      </div>
      {proposalId ? (
        <>
          <TaskLink to="/proposals">Все предложения задачи</TaskLink>
          <ProposalOrigin items={index.data} proposalId={proposalId} />
          <ProposalCard key={proposalId} taskId={taskId} messageId={proposalId} />
        </>
      ) : (
        <ProposalWorkspace index={index} />
      )}
    </section>
  );
}

type ProposalIndexQuery = UseQueryResult<ProposalIndexItem[], Error>;

function ProposalWorkspace({ index }: { index: ProposalIndexQuery }) {
  const [search] = useSearchParams();
  const [creating, setCreating] = useState(false);
  const targeted = search.has('run') || search.has('chat');
  const empty = index.isSuccess && index.data.length === 0;
  if (targeted || empty)
    return (
      <>
        <ArchitectureEntry />
        <ProposalHistory index={index} />
      </>
    );
  return (
    <>
      <ProposalHistory index={index} />
      <Button
        variant="outline"
        aria-expanded={creating}
        aria-controls="proposal-creation"
        onClick={() => setCreating(!creating)}
      >
        {creating ? 'Скрыть подготовку' : 'Подготовить новое предложение'}
      </Button>
      {creating && (
        <div id="proposal-creation" role="region" aria-label="Подготовка предложения">
          <ArchitectureEntry />
        </div>
      )}
    </>
  );
}

function ProposalHistory({ index }: { index: ProposalIndexQuery }) {
  return (
    <section className="entry-panel" aria-labelledby="proposal-list-title">
      <h2 id="proposal-list-title">История предложений</h2>
      {index.isPending && <p role="status">Загружаем предложения задачи…</p>}
      {index.isError && (
        <QueryError
          error={index.error}
          retry={() => {
            void index.refetch();
          }}
        />
      )}
      {index.data?.length === 0 && (
        <p>Предложений пока нет. Подготовьте основание и запросите первое решение.</p>
      )}
      {index.data && <ProposalList items={index.data} />}
    </section>
  );
}

function ProposalOrigin({
  items,
  proposalId,
}: {
  items: ProposalIndexItem[] | undefined;
  proposalId: string;
}) {
  const item = items?.find((entry) => entry.proposal_id === proposalId);
  const revisions = items?.filter((entry) => entry.parent_proposal_id === proposalId) ?? [];
  return (
    <>
      {item && (
        <p>
          <TaskLink to={`/chats/${item.chat_id}#proposal-${item.proposal_id}`}>
            Исходное обсуждение
          </TaskLink>{' '}
          · Черновик №{item.base_version}
        </p>
      )}
      {revisions.map((revision) => (
        <p key={revision.proposal_id}>
          <TaskLink to={`/proposals/${revision.proposal_id}`}>
            Открыть исправленное предложение
          </TaskLink>{' '}
          · {revision.request_text}
        </p>
      ))}
    </>
  );
}

function ProposalList({ items }: { items: ProposalIndexItem[] }) {
  return (
    <ol className="proposal-index">
      {items.map((item) => (
        <li key={item.proposal_id}>
          <div>
            <TaskLink to={`/proposals/${item.proposal_id}`}>{item.request_text}</TaskLink>
            <p>
              {item.requirement.code ? `${item.requirement.code} · ` : ''}
              {item.requirement.title}
            </p>
            <small>
              Черновик №{item.base_version} · {new Date(item.created_at).toLocaleString('ru-RU')}
            </small>
          </div>
          <div>
            <span>{indexStatuses[item.status]}</span>
            <TaskLink to={`/chats/${item.chat_id}#proposal-${item.proposal_id}`}>
              Обсуждение
            </TaskLink>
          </div>
        </li>
      ))}
    </ol>
  );
}
const indexStatuses: Readonly<Record<ProposalIndexItem['status'], string>> = {
  running: 'Подготовка',
  ready: 'Готово к рассмотрению',
  needs_input: 'Нужно уточнение',
  invalid: 'Ошибка структуры',
  failed: 'Не удалось подготовить',
  cancelled: 'Отменено',
  interrupted: 'Прервано',
  rejected: 'Отклонено',
  superseded: 'Есть исправление',
  stale: 'Основание изменилось',
  already_accounted: 'Уже учтено',
  accepted: 'Принято в черновик',
};

function ArchitectureEntry() {
  const { taskId, key } = useTaskScope();
  const draft = useQuery({
    queryKey: [...key, 'architecture-entry'],
    queryFn: () => architectureDraft(taskId),
    retry: false,
  });
  const command = useEntryCommand();
  if (draft.isPending) return <p role="status">Загружаем основание модели…</p>;
  if (draft.isError)
    return (
      <QueryError
        error={draft.error}
        retry={() => {
          void draft.refetch();
        }}
      />
    );
  return (
    <>
      <AnalysisBasis draft={draft.data} command={command} />
      <EntryCommandStatus command={command} />
      <Button
        variant="ghost"
        disabled={command.blocked || draft.isFetching}
        onClick={() => {
          void draft.refetch();
        }}
      >
        Обновить основание
      </Button>
      <PreparedArchitecture draft={draft.data} command={command} />
    </>
  );
}
function EntryCommandStatus({ command }: { command: ReturnType<typeof useEntryCommand> }) {
  return (
    <>
      {command.mutation.isPending && <p role="status">Проверяем и сохраняем основание…</p>}
      {command.mutation.isError && <p role="alert">{entryError(command.mutation.error)}</p>}
      {command.pending && !command.mutation.isPending && (
        <div className="notice">
          <p>
            Исход команды не подтверждён. Повтор сохранит исходные анализ, цикл, редакцию и
            содержимое каталога.
          </p>
          <Button
            onClick={() => {
              if (command.pending) command.mutation.mutate(command.pending);
            }}
          >
            Проверить / повторить импорт
          </Button>
        </div>
      )}
    </>
  );
}
function PreparedArchitecture({
  draft,
  command,
}: {
  draft: DraftView | null;
  command: ReturnType<typeof useEntryCommand>;
}) {
  if (!draft) return null;
  if (!draft.validation.valid)
    return (
      <p role="alert">
        Текущий черновик не прошёл структурную проверку. Исправьте его до подготовки предложений.
      </p>
    );
  const model = draft.model;
  if (!model?.analysis) return null;
  return (
    <>
      {model.objects.length === 0 && model.views.length === 0 ? (
        <CatalogImport key={draft.version} draft={draft} command={command} />
      ) : (
        <AvailableViews draft={draft} />
      )}
      {model.views.length > 0 && <ProposalDiscussion />}
    </>
  );
}
function AvailableViews({ draft }: { draft: DraftView }) {
  return (
    <section className="entry-panel">
      <h2>Доступные виды</h2>
      <p>
        Черновик №{draft.version}. Каталог: {draft.model?.objects.length ?? 0} объектов.
      </p>
      <ul>
        {draft.model?.views.map((view) => (
          <li key={view.id}>{view.name}</li>
        ))}
      </ul>
      {draft.model?.views.length === 0 && (
        <p>Именованных видов нет. Для предложения требуется существующий логический вид.</p>
      )}
    </section>
  );
}
function ProposalDiscussion() {
  const scope = useTaskScope();
  const client = useQueryClient();
  const [search, setSearch] = useSearchParams();
  const [chatId, setChatId] = useState(search.get('chat') ?? '');
  const chats = useQuery({
    queryKey: [...scope.key, 'chats'],
    queryFn: () => scope.request('/chats', z.array(chatSchema)),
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
      await client.invalidateQueries({ queryKey: [...scope.key, 'chats'] });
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
