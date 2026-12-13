import { type UseQueryResult } from '@tanstack/react-query';
import { type ProposalIndexItem } from '../../shared/api/resources/architecture-entry';
import { displayText, displayTitle } from '../../shared/ui/content/display-text';
import { QueryError } from '../../shared/ui/feedback/query-error';
import { TaskLink } from '../../shared/ui/navigation/task-link';
export type ProposalIndexQuery = UseQueryResult<ProposalIndexItem[], Error>;

export function ProposalHistory({ index }: { index: ProposalIndexQuery }) {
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

export function ProposalOrigin({
  items,
  proposalId,
}: {
  items: ProposalIndexItem[] | undefined;
  proposalId: string;
}) {
  const revisions = items?.filter((entry) => entry.parent_proposal_id === proposalId) ?? [];
  return (
    <>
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
            <TaskLink to={`/proposals/${item.proposal_id}`}>
              {displayText(item.request_text)}
            </TaskLink>
            <p>
              {'code' in item.requirement &&
              item.requirement.code &&
              !displayTitle(item.requirement.title).startsWith(`${item.requirement.code} · `)
                ? `${item.requirement.code} · `
                : ''}
              {displayTitle(item.requirement.title)}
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
