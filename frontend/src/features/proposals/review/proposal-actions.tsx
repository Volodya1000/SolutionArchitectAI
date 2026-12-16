import { useEffect, useRef, useState } from 'react';
import {
  proposalError,
  startProposalSchema,
  type PendingProposalDecision,
  type ProposalProgress,
  type ProposalView,
} from '../../../shared/api/resources/proposals';
import { sessionStore } from '../../../shared/storage/session-storage';
import { readStoredCommand } from '../../../shared/storage/stored-command';
import { Button } from '../../../shared/ui/button';
import { ProposalForm } from '../creation/proposal-form';
import { useProposalDecision } from '../hooks/use-proposal-command';

export function ProposalActions({
  progress,
  proposal,
  taskId,
}: {
  progress: ProposalProgress;
  proposal: ProposalView | undefined;
  taskId: string;
}) {
  const [rejecting, setRejecting] = useState(false);
  const [revising, setRevising] = useState(() =>
    Boolean(
      readStoredCommand(
        `pending-proposal:${taskId}:${progress.chat_id}:${progress.proposal_id}`,
        startProposalSchema,
      ),
    ),
  );
  const decision = useProposalDecision(progress, taskId);
  const blocked = decision.mutation.isPending || Boolean(decision.pending);
  const actions = decisionActions(proposal);
  const showingReason = rejecting && actions.includes('reject');
  const canCancel =
    progress.actions.includes('cancel') && (proposal ?? progress).status === 'running';
  const decide = (action: PendingProposalDecision['action'], reason: string | null) => {
    decision.mutation.mutate({
      action,
      command: {
        operation_id: crypto.randomUUID(),
        expected_review_digest: action === 'cancel' ? null : (proposal?.review_digest ?? null),
        expected_version: progress.base_version,
        reason,
      },
    });
  };
  return (
    <div className="proposal-actions" data-rejecting={showingReason}>
      <DecisionButtons
        actions={showingReason ? actions.filter((a) => a !== 'accept') : actions}
        afterRejection={canCorrectRejection(proposal)}
        canCancel={canCancel}
        blocked={blocked}
        reject={() => setRejecting(!rejecting)}
        revise={() => setRevising(!revising)}
        decide={decide}
      />
      {showingReason && (
        <ProposalRejection
          dialogue={proposal?.design_scope === 'architecture_dialogue'}
          storageKey={`proposal-reject-reason:${taskId}:${progress.proposal_id}`}
          blocked={blocked}
          onReject={(reason) => decide('reject', reason)}
        />
      )}
      {revising && proposal && <ProposalRevision taskId={taskId} proposal={proposal} />}
      <ProposalDecisionStatus decision={decision} />
    </div>
  );
}

function ProposalRejection({
  dialogue,
  storageKey,
  blocked,
  onReject,
}: {
  dialogue: boolean;
  storageKey: string;
  blocked: boolean;
  onReject: (reason: string) => void;
}) {
  const input = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    input.current?.focus();
  }, []);
  const [reason, setReason] = useState(() => sessionStore.get(storageKey) ?? '');
  return (
    <div className="proposal-form">
      <label>
        Причина отклонения
        <textarea
          ref={input}
          value={reason}
          disabled={blocked}
          onChange={(event) => {
            setReason(event.target.value);
            sessionStore.set(storageKey, event.target.value);
          }}
        />
      </label>
      {dialogue && <small>Укажите, что следует исправить, хотя бы в двух словах.</small>}
      <Button
        disabled={blocked || !reason.trim() || (dialogue && reason.trim().split(/\s+/).length < 2)}
        onClick={() => onReject(reason.trim())}
      >
        Подтвердить отклонение
      </Button>
    </div>
  );
}

function ProposalDecisionStatus({
  decision,
}: {
  decision: ReturnType<typeof useProposalDecision>;
}) {
  return (
    <>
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
    </>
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
  canCancel,
  afterRejection,
  blocked,
  reject,
  revise,
  decide,
}: {
  actions: ProposalView['actions'];
  canCancel: boolean;
  afterRejection: boolean;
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
          {afterRejection ? 'Уточнить после отказа' : 'Исправить'}
        </Button>
      )}
      {canCancel && (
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

function decisionActions(proposal: ProposalView | undefined) {
  const actions =
    proposal?.design_scope === 'initial_architecture' ||
    proposal?.design_scope === 'architecture_dialogue'
      ? proposal.actions.filter((a) => a !== 'revise')
      : (proposal?.actions ?? []);
  return actions;
}

function canCorrectRejection(proposal: ProposalView | undefined) {
  return proposal?.status === 'rejected' && Boolean(proposal.discussion);
}
