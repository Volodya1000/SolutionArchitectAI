import { sessionStore } from '../../../shared/storage/session-storage';
import { proposalDraftKey } from '../creation/proposal-draft';
import type { ProposalView } from '../../../shared/api/resources/proposals';
import { TaskLink } from '../../../shared/ui/navigation/task-link';
import {
  ApprovedRequirement,
  AddendumSnapshot,
  DiscussionDecisions,
  PendingWork,
} from './discussion-basis';

export function DiscussionReview({ proposal }: { proposal: ProposalView }) {
  const basis = proposal.discussion;
  if (!basis) return null;
  const { refinement, selection, addendum, decisions } = basis;
  return (
    <section className="discussion-handoff" aria-label="Основания из обсуждения">
      <h4>Основания из обсуждения · черновик №{proposal.base_version}</h4>
      {proposal.status === 'stale' && (
        <p role="alert">
          Предложение устарело. Закреплённые тексты доступны для копирования.{' '}
          <TaskLink to={`/chats/${proposal.chat_id}`}>
            Проверить основания и подготовить новую редакцию
          </TaskLink>
        </p>
      )}
      {!proposal.actions.includes('revise') && <StaleInput proposal={proposal} />}
      <ApprovedRequirement refinement={refinement} />
      <details>
        <summary>Закреплённые версии источников · {basis.source_versions.length}</summary>
        {basis.source_versions.map((source) => (
          <p key={source.version_id}>
            <TaskLink to={`/documents?version=${source.version_id}`}>{source.version_id}</TaskLink>{' '}
            · SHA-256 {source.sha256}
          </p>
        ))}
      </details>
      <DiscussionDecisions decisions={decisions} selection={selection} />
      {addendum ? <AddendumSnapshot addendum={addendum} /> : <p>Дополнение к BRD не выбрано.</p>}
      <PendingWork analysis={refinement.basis.analysis} />
      {proposal.diff.length > 0 && (
        <section aria-label="Согласованность проекций">
          <h4>Согласованность проекций</h4>
          <p>
            Обе проекции опираются на один черновик №{proposal.base_version}. Назначение
            ответственности может изменить состав логического вида. Потоки данных и вызовы систем
            проверяйте отдельно.
          </p>
          {proposal.candidate_digest && (
            <p>Контрольная сумма общего варианта · {proposal.candidate_digest}</p>
          )}
          <p>
            {proposal.status === 'ready' || proposal.status === 'accepted'
              ? 'Вариант прошёл структурную проверку. Сверьте назначение компонента с обеими проекциями.'
              : 'Перед принятием требуется актуальная проверка варианта.'}
          </p>
        </section>
      )}
    </section>
  );
}

function StaleInput({ proposal }: { proposal: ProposalView }) {
  const key = proposalDraftKey(proposal.task_id, proposal.chat_id, proposal, undefined);
  const request = sessionStore.get(key);
  const feedback = sessionStore.get(key + ':feedback');
  const rejection = sessionStore.get(
    `proposal-reject-reason:${proposal.task_id}:${proposal.proposal_id}`,
  );
  if (!request && !feedback && !rejection) return null;
  return (
    <div className="proposal-form">
      {request && (
        <label>
          Прежний запрос
          <textarea readOnly value={request} />
        </label>
      )}
      {feedback && (
        <label>
          Прежняя правка
          <textarea readOnly value={feedback} />
        </label>
      )}
      {rejection && (
        <label>
          Прежняя причина отклонения
          <textarea readOnly value={rejection} />
        </label>
      )}
    </div>
  );
}
