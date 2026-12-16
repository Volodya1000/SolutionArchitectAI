import { startProposalSchema } from '../../../shared/api/resources/proposals';
import { useStoredCommand } from '../../../shared/hooks/use-stored-command';
import { proposalCommandKey } from '../hooks/use-proposal-command';
import { useState } from 'react';
import type { RefinementReview } from '../../../shared/api/resources/requirement-refinements';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { sessionStore } from '../../../shared/storage/session-storage';
import { Button } from '../../../shared/ui/button';
import { ProposalForm } from '../creation/proposal-form';

export function DiscussionHandoff({
  review,
  chatId,
}: {
  review: RefinementReview;
  chatId: string;
}) {
  const { taskId } = useTaskScope();
  const key = `architecture-handoff:${taskId}:${chatId}`;
  const [id, setId] = useState(() => sessionStore.get(key));
  const { pending } = useStoredCommand(
    proposalCommandKey(taskId, chatId, null, 'discussion:' + id),
    startProposalSchema,
  );
  const active = review.events.findLast(
    (event) => event.receipt?.id === review.basis.previous_id,
  )?.receipt;
  const selected = review.events.find((event) => event.receipt?.id === id)?.receipt;
  const choose = (next: string | null) => {
    if (next) sessionStore.set(key, next);
    else sessionStore.remove(key);
    setId(next);
  };
  if (!selected)
    return active && <Button onClick={() => choose(active.id)}>Передать в архитектуру</Button>;
  const stale = selected.id !== active?.id || !review.basis.sources_current;
  return (
    <section aria-label="Основания архитектурного предложения" className="discussion-handoff">
      <h3>Назначение ответственности компонента</h3>
      {stale && (
        <div role="alert">
          <p>
            Согласованное основание изменилось. Текст прежней редакции доступен для копирования.
          </p>
          {active && active.id !== selected.id && (
            <Button disabled={Boolean(pending)} onClick={() => choose(active.id)}>
              Перейти к согласованной редакции №{active.revision}
            </Button>
          )}
        </div>
      )}
      <ProposalForm
        key={selected.id}
        taskId={taskId}
        chatId={chatId}
        refinement={selected}
        stale={stale}
      />
      <Button variant="ghost" disabled={Boolean(pending)} onClick={() => choose(null)}>
        Скрыть подготовку предложения
      </Button>
    </section>
  );
}
