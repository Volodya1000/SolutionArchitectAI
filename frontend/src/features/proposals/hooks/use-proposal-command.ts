import { commandOutcomeUnknown } from '../../../shared/api/errors/command-errors';
import { refreshArchitecture } from '../../../shared/api/queries/architecture-cache';
import { useQueryClient } from '@tanstack/react-query';
import {
  decideProposal,
  pendingProposalDecisionSchema,
  startProposal,
  startProposalSchema,
  type PendingProposalDecision,
  type ProposalProgress,
  type ProposalReceipt,
  type StartProposal,
} from '../../../shared/api/resources/proposals';
import { taskKeys } from '../../../shared/api/queries/query-keys';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { useCommandMutation } from '../../../shared/hooks/use-command-mutation';
import { proposalProgressKey } from './use-proposal-queries';

function useProposalRefresh(taskId: string) {
  const { key: scopeKey } = useTaskScope();
  const client = useQueryClient();
  return async ({ proposal_id, chat_id, parent_proposal_id, status }: ProposalReceipt) => {
    await Promise.all([
      client.invalidateQueries({ queryKey: taskKeys(scopeKey).proposalIndex() }),
      status === 'accepted'
        ? refreshArchitecture(client, scopeKey, taskId)
        : client.invalidateQueries({ queryKey: taskKeys(scopeKey).architectureEntry() }),
      client.invalidateQueries({ queryKey: taskKeys(scopeKey).chat(chat_id) }),
      client.invalidateQueries({ queryKey: taskKeys(scopeKey).proposalMessages(taskId, chat_id) }),
      client.invalidateQueries({ queryKey: proposalProgressKey(taskId, proposal_id, scopeKey) }),
      parent_proposal_id &&
        client.invalidateQueries({
          queryKey: proposalProgressKey(taskId, parent_proposal_id, scopeKey),
        }),
    ]);
  };
}

export function useProposalCommand(
  taskId: string,
  chatId: string,
  parentId: string | null = null,
  sourceSketchId?: string,
) {
  const key = proposalCommandKey(taskId, chatId, parentId, sourceSketchId);
  const refresh = useProposalRefresh(taskId);
  return useCommandMutation({
    key,
    schema: startProposalSchema,
    execute: (command: StartProposal) => startProposal(taskId, chatId, command),
    outcomeUnknown: commandOutcomeUnknown,
    onSuccess: refresh,
  });
}

export const proposalCommandKey = (
  taskId: string,
  chatId: string,
  parentId: string | null = null,
  sourceSketchId?: string,
) => `pending-proposal:${taskId}:${chatId}:${parentId ?? sourceSketchId ?? 'new'}`;

export function useProposalDecision(progress: ProposalProgress, taskId: string) {
  const key = `pending-proposal-decision:${taskId}:${progress.proposal_id}`;
  const refresh = useProposalRefresh(taskId);
  return useCommandMutation({
    key,
    schema: pendingProposalDecisionSchema,
    execute: (decision: PendingProposalDecision) =>
      decideProposal(taskId, progress.proposal_id, decision),
    outcomeUnknown: commandOutcomeUnknown,
    onSuccess: refresh,
  });
}
