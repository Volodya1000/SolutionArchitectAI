import { TaskLink } from '../../../shared/ui/navigation/task-link';
import { DecisionSummary, NextVariants } from './dialogue-summary';
import { DialogueAdjustment } from './dialogue-adjustment';
import { FirstComposition } from './first-composition';
import { useEffect, useRef, useState, type RefObject } from 'react';
import {
  proposalError,
  type ProposalProgress,
  type ProposalView,
} from '../../../shared/api/resources/proposals';
import { Button } from '../../../shared/ui/button';
import { useProposalQueries } from '../hooks/use-proposal-queries';
import { ProposalActions } from './proposal-actions';

import { ProposalReview } from './proposal-review';
const statuses: Readonly<Record<ProposalView['status'], string>> = {
  running: 'ИИ готовит предложение…',
  ready: 'Готово к рассмотрению',
  needs_input: 'Нужно уточнение',
  invalid: 'Предложение не прошло проверку',
  failed: 'Не удалось подготовить предложение',
  cancelled: 'Предложение отменено',
  interrupted: 'Подготовка прервана',
  rejected: 'Отклонено',
  superseded: 'Заменено исправленным предложением',
  stale: 'База предложения изменилась',
  already_accounted: 'Изменение уже учтено',
  accepted: 'Принято в черновик',
};

export function ProposalCard({
  taskId,
  messageId,
  standalone = false,
}: {
  taskId: string;
  messageId: string;
  standalone?: boolean;
}) {
  const { progress, review, refresh } = useProposalQueries(taskId, messageId);
  const waiting = progress.data?.status === 'running';
  const article = useRef<HTMLElement>(null);
  useEffect(() => {
    if (window.location.hash === `#proposal-${messageId}` && article.current && review.isSuccess) {
      article.current.focus({ preventScroll: true });
      article.current.scrollIntoView?.({ block: 'start' });
    }
  }, [messageId, review.isSuccess]);
  const proposal = review.isSuccess ? review.data : undefined;
  if (progress.isPending) return <p role="status">Открываем сохранённое предложение…</p>;
  if (isChatDesign(standalone, proposal))
    return <ChatDesign proposal={proposal} article={article} />;
  return (
    <>
      {progress.isError && <div role="alert">{proposalError(progress.error)}</div>}
      {progress.isSuccess && (
        <article
          ref={article}
          tabIndex={-1}
          className="proposal-card"
          aria-label="Предложение изменения модели"
          id={`proposal-${progress.data.proposal_id}`}
        >
          <ProposalHeading
            proposal={proposal}
            progress={progress.data}
            standalone={standalone}
            taskId={taskId}
          />
          {review.isError && <div role="alert">{proposalError(review.error)}</div>}
          <ReviewActions
            standalone={standalone}
            key={messageId}
            proposal={proposal}
            progress={progress.data}
            taskId={taskId}
          />
        </article>
      )}
      {waiting ? (
        <p className="notice">
          Результат появится здесь автоматически. Можно закрыть страницу и вернуться через историю
          предложений. Повторно запускать генерацию не нужно.
        </p>
      ) : (
        <Button
          variant="ghost"
          disabled={[progress.isFetching, review.isFetching].some(Boolean)}
          onClick={() => {
            void refresh();
          }}
        >
          Обновить предложение
        </Button>
      )}
    </>
  );
}

function isChatDesign(
  standalone: boolean,
  proposal: ProposalView | undefined,
): proposal is ProposalView & { first_design: NonNullable<ProposalView['first_design']> } {
  return !standalone && Boolean(proposal?.first_design);
}

function ChatDesign({
  article,
  proposal,
}: {
  article: RefObject<HTMLElement | null>;
  proposal: ProposalView & { first_design: NonNullable<ProposalView['first_design']> };
}) {
  return (
    <article
      ref={article}
      tabIndex={-1}
      className="proposal-card chat-design-summary"
      aria-label="Предложение изменения модели"
      id={'proposal-' + proposal.proposal_id}
    >
      <h3>{proposal.first_design.design.system.name}</h3>
      <span role="status">{statuses[proposal.status]}</span>
      <TaskLink className="text-link" to={'/proposals/' + proposal.proposal_id}>
        Открыть предложение
      </TaskLink>
      {proposal.accepted_version && (
        <TaskLink className="text-link" to={'/artifacts?exportDraft=' + proposal.accepted_version}>
          Схемы и каталоги
        </TaskLink>
      )}
    </article>
  );
}

function proposalStatus(proposal: ProposalView | undefined, progress: ProposalProgress) {
  if (proposal?.design_scope === 'architecture_dialogue' && proposal.status === 'already_accounted')
    return 'Объяснение · модель без изменений';
  return statuses[proposal?.status ?? progress.status];
}

function ProposalHeading({
  proposal,
  progress,
  standalone,
  taskId,
}: {
  proposal: ProposalView | undefined;
  progress: ProposalProgress;
  standalone: boolean;
  taskId: string;
}) {
  return (
    <header className="proposal-heading">
      {!proposal && <h3>Предложение изменения</h3>}
      <p>
        {standalone ? (
          <a href={`/tasks/${taskId}/chats/${progress.chat_id}#proposal-${progress.proposal_id}`}>
            Исходное обсуждение
          </a>
        ) : (
          <a href={`/tasks/${taskId}/proposals/${progress.proposal_id}`}>Открыть предложение</a>
        )}
      </p>
      <p className="proposal-status">
        <span role="status">
          {progress.status === 'running' && (
            <span className="proposal-loading" aria-hidden="true" />
          )}
          {proposalStatus(proposal, progress)}
        </span>
        {(!proposal || proposal.accepted_version) && (
          <small>
            {' '}
            · {proposal?.accepted_version ? `черновик №${proposal.accepted_version} · ` : ''}
            основание №{progress.base_version}
          </small>
        )}
      </p>
    </header>
  );
}

function ReviewActions({
  standalone,
  proposal,
  progress,
  taskId,
}: {
  proposal: ProposalView | undefined;
  progress: ProposalProgress;
  taskId: string;
  standalone: boolean;
}) {
  const [editing, edit] = useState(false);

  const actions = !editing && (
    <ProposalActions progress={progress} proposal={proposal} taskId={taskId} />
  );

  const dialogue = proposal?.design_scope === 'architecture_dialogue';
  const compact = dialogue && !standalone;
  return (
    <>
      <DecisionSummary proposal={proposal}>{!proposal?.discussion && actions}</DecisionSummary>
      {chatVariants(proposal, standalone, taskId)}
      {proposal && <ReviewContent {...{ proposal, taskId, compact, editing, edit }} />}
      {proposal?.discussion && actions}
    </>
  );
}

function chatVariants(proposal: ProposalView | undefined, standalone: boolean, taskId: string) {
  if (standalone || !proposal) return null;
  const replaced = proposal.discussion && proposal.status === 'superseded';
  if (!replaced && proposal.design_scope !== 'architecture_dialogue') return null;
  return <NextVariants proposal={proposal} taskId={taskId} />;
}

function ReviewContent({
  proposal,
  taskId,
  compact,
  editing,
  edit,
}: {
  proposal: ProposalView;
  taskId: string;
  compact: boolean;
  editing: boolean;
  edit: (value: boolean) => void;
}) {
  return (
    <>
      {proposal.first_design && (
        <FirstComposition
          proposal={proposal}
          review={proposal.first_design}
          editing={editing}
          edit={edit}
        />
      )}
      {proposal.dialogue_plan && proposal.actions.includes('revise') && (
        <DialogueAdjustment
          proposal={proposal}
          plan={proposal.dialogue_plan}
          editing={editing}
          edit={edit}
        />
      )}
      <ProposalReview compact={compact} proposal={proposal} taskId={taskId} />
    </>
  );
}
