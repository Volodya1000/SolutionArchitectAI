import { useState } from 'react';
import {
  proposalError,
  startProposalSchema,
  type PendingProposalDecision,
  type ProposalView,
} from '../../shared/api/proposals';
import { Button } from '../../shared/ui/button';
import { sessionStore } from '../../shared/ui/session-storage';
import { readStoredCommand } from './pending-command';
import { ProposalForm } from './proposal-picker';
import { useProposalDecision } from './use-proposal-command';

export function ProposalActions({ proposal, taskId }: { proposal: ProposalView; taskId: string }) {
  const [rejecting, setRejecting] = useState(false);
  const [revising, setRevising] = useState(() =>
    Boolean(
      readStoredCommand(
        `pending-proposal:${taskId}:${proposal.chat_id}:${proposal.proposal_id}`,
        startProposalSchema,
      ),
    ),
  );
  const reasonKey = `proposal-reject-reason:${taskId}:${proposal.proposal_id}`;
  const [reason, setReason] = useState(() => sessionStore.get(reasonKey) ?? '');
  const decision = useProposalDecision(proposal, taskId);
  const blocked = decision.mutation.isPending || Boolean(decision.pending);
  const decide = (action: PendingProposalDecision['action'], reason: string | null) => {
    decision.mutation.mutate({
      action,
      command: {
        operation_id: crypto.randomUUID(),
        expected_review_digest: proposal.review_digest,
        expected_version: proposal.base_version,
        reason,
      },
    });
  };
  return (
    <div className="proposal-actions">
      <DecisionButtons
        actions={proposal.actions}
        blocked={blocked}
        reject={() => setRejecting(!rejecting)}
        revise={() => setRevising(!revising)}
        decide={decide}
      />
      {rejecting && proposal.actions.includes('reject') && (
        <div className="proposal-form">
          <label>
            Причина отклонения
            <textarea
              value={reason}
              disabled={blocked}
              onChange={(event) => {
                setReason(event.target.value);
                sessionStore.set(reasonKey, event.target.value);
              }}
            />
          </label>
          <Button
            disabled={blocked || !reason.trim()}
            onClick={() => decide('reject', reason.trim())}
          >
            Подтвердить отклонение
          </Button>
        </div>
      )}
      {revising && <ProposalRevision taskId={taskId} proposal={proposal} />}
      {decision.mutation.isPending && <p role="status">Сохраняем решение…</p>}
      {decision.mutation.isError && <p role="alert">{proposalError(decision.mutation.error)}</p>}
      {decision.pending && !decision.mutation.isPending && (
        <div className="notice">
          <p>
            Исход решения не подтверждён. Повтор использует исходную команду и рассмотренную
            редакцию.
          </p>
          <Button
            onClick={() => {
              if (decision.pending) decision.mutation.mutate(decision.pending);
            }}
          >
            Проверить / повторить решение
          </Button>
        </div>
      )}
    </div>
  );
}

function ProposalRevision({ taskId, proposal }: { taskId: string; proposal: ProposalView }) {
  const pending = readStoredCommand(
    `pending-proposal:${taskId}:${proposal.chat_id}:${proposal.proposal_id}`,
    startProposalSchema,
  );
  if (!proposal.actions.includes('revise') && !pending) return null;
  return <ProposalForm taskId={taskId} chatId={proposal.chat_id} parent={proposal} />;
}

function DecisionButtons({
  actions,
  blocked,
  reject,
  revise,
  decide,
}: {
  actions: string[];
  blocked: boolean;
  reject: () => void;
  revise: () => void;
  decide: (action: PendingProposalDecision['action'], reason: string | null) => void;
}) {
  return (
    <div className="proposal-action-buttons">
      {actions.includes('reject') && (
        <Button variant="outline" disabled={blocked} onClick={reject}>
          Отклонить
        </Button>
      )}
      {actions.includes('revise') && (
        <Button variant="outline" disabled={blocked} onClick={revise}>
          Исправить
        </Button>
      )}
      {actions.includes('cancel') && (
        <Button variant="outline" disabled={blocked} onClick={() => decide('cancel', null)}>
          Отменить предложение
        </Button>
      )}
      {actions.includes('accept') && (
        <Button disabled={blocked} onClick={() => decide('accept', null)}>
          Принять в черновик
        </Button>
      )}
    </div>
  );
}
