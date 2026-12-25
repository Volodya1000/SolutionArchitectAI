import { useQuery } from '@tanstack/react-query';
import { useSyncExternalStore } from 'react';
import { z } from 'zod';
import { ApiError } from '../../../shared/api/errors/api-error';
import { taskKeys } from '../../../shared/api/queries/query-keys';
import {
  proposalError,
  readProposal,
  type ProposalView,
  type StartFirstDesign,
} from '../../../shared/api/resources/proposals';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { sessionStore } from '../../../shared/storage/session-storage';
import { Button } from '../../../shared/ui/button';
import { TaskLink } from '../../../shared/ui/navigation/task-link';
import { firstDesignCommand, type FirstDesignBasis } from '../creation/first-design-command';
import { FirstOutcome } from '../first-launch';
import { useFirstCommand } from '../hooks/use-proposal-command';

type Recovery = { proposal: ProposalView; basis: FirstDesignBasis };
type Change = NonNullable<StartFirstDesign['change']>;
const receiptId = z.uuid();

export function RetryFirstDesign({ proposal }: { proposal: ProposalView }) {
  const basis = proposal.requirement;
  if (
    proposal.design_scope !== 'initial_architecture' ||
    !['failed', 'interrupted', 'cancelled'].includes(proposal.status) ||
    !('digest' in basis)
  )
    return null;
  return <DesignRecovery proposal={proposal} basis={basis} />;
}

function DesignRecovery({ proposal, basis }: Recovery) {
  // Remember only the receipt ID. Returning to a failed card opens the new
  // attempt instead of submitting another one, even if the request finished away.
  const key = 'design-retry-result:' + proposal.task_id + ':' + proposal.proposal_id;
  const stored = useSyncExternalStore(sessionStore.subscribe, () => sessionStore.get(key));
  const opened = receiptId.safeParse(stored).data;
  const command = useFirstCommand(proposal.chat_id, proposal.proposal_id, (receipt) =>
    sessionStore.set(key, receipt.proposal_id),
  );
  if (opened)
    return (
      <TaskLink className="text-link" to={'/proposals/' + opened}>
        Открыть повторный запрос
      </TaskLink>
    );
  const query = new URLSearchParams({
    run: basis.run_id,
    cycle: String(basis.cycle),
    resume: String(basis.resume_version),
  });
  const error = command.mutation.error;
  const conflict = error instanceof ApiError && error.status === 409;
  const start = (change?: Change) =>
    command.mutation.mutate({ ...firstDesignCommand(proposal, basis), ...(change && { change }) });
  return (
    <section className="proposal-form" aria-label="Повторная подготовка предложения">
      <p>
        Повторим тот же запрос для редакции №{proposal.base_version}. Без вашего подтверждения
        черновик не изменится.
      </p>
      {!command.pending && !command.mutation.isPending && !conflict && (
        <RetryAction proposal={proposal} basis={basis} start={start} />
      )}
      <FirstOutcome command={command} />
      <TaskLink className="text-link" to={'/proposals?' + query.toString()}>
        Сверить требования и выбрать основание
      </TaskLink>
    </section>
  );
}

function RetryAction({ proposal, basis, start }: Recovery & { start: (change?: Change) => void }) {
  const parentId = proposal.parent_proposal_id;
  if (!parentId && basis.previous?.source !== 'proposal')
    return <Button onClick={() => start()}>Повторить генерацию</Button>;
  if (
    !parentId ||
    basis.previous?.source !== 'proposal' ||
    proposal.request_text !== basis.previous.instruction
  )
    return <p>Откройте исходное предложение и проверьте выбранный состав заново.</p>;
  return (
    <RetryRevision
      proposal={proposal}
      parentId={parentId}
      instruction={basis.previous.instruction}
      start={start}
    />
  );
}

function RetryRevision({
  proposal,
  parentId,
  instruction,
  start,
}: {
  proposal: ProposalView;
  parentId: string;
  instruction: string;
  start: (change: Change) => void;
}) {
  const scope = useTaskScope();
  const parent = useQuery({
    queryKey: [...taskKeys(scope.key).proposal(scope.taskId, parentId), 'retry'],
    queryFn: ({ signal }) => readProposal(scope.taskId, parentId, signal),
    retry: false,
    gcTime: 0,
  });
  if (parent.isPending) return <p role="status">Проверяем предыдущий вариант…</p>;
  if (parent.isError)
    return (
      <div role="alert">
        {proposalError(parent.error)}
        <Button variant="ghost" onClick={() => void parent.refetch()}>
          Проверить предыдущий вариант
        </Button>
      </div>
    );
  const digest = parent.data.review_digest;
  if (!digest || !canRevise(parent.data, proposal))
    return (
      <p>Предыдущий вариант уже рассмотрен или недоступен для исправления. Сверьте основание.</p>
    );
  return (
    <Button
      disabled={parent.isFetching}
      onClick={() => start({ parent_id: parentId, review_digest: digest, instruction })}
    >
      Повторить генерацию
    </Button>
  );
}

function canRevise(parent: ProposalView, proposal: ProposalView) {
  return (
    parent.status === 'ready' &&
    parent.actions.includes('revise') &&
    parent.design_scope === 'initial_architecture' &&
    parent.proposal_id === proposal.parent_proposal_id &&
    parent.chat_id === proposal.chat_id &&
    parent.task_id === proposal.task_id &&
    parent.base_version === proposal.base_version &&
    parent.base_digest === proposal.base_digest
  );
}
