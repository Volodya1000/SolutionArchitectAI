import { refreshArchitecture } from '../../../shared/api/architecture-cache';
import { useQueryClient } from '@tanstack/react-query';
import {
  decideProposal,
  pendingProposalDecisionSchema,
  proposalOutcomeUnknown,
  startProposal,
  startProposalSchema,
  type PendingProposalDecision,
  type ProposalProgress,
  type ProposalReceipt,
  type StartProposal,
} from '../../../shared/api/proposals';
import { taskKeys } from '../../../shared/api/query-keys';
import { useTaskScope } from '../../../shared/api/task-context';
import { useCommandMutation } from '../../../shared/hooks/use-command-mutation';
import { proposalProgressKey } from './use-proposal-queries';

function useProposalRefresh(taskId: string) {
  const { key: scopeKey } = useTaskScope();
  const client = useQueryClient();
  return async ({ proposal_id, chat_id, parent_proposal_id, status }: ProposalReceipt) => {
    if (status === 'accepted') await refreshArchitecture(client, scopeKey, taskId);
    await Promise.all([
      client.invalidateQueries({ queryKey: taskKeys(scopeKey).proposalIndex() }),
      client.invalidateQueries({ queryKey: taskKeys(scopeKey).architectureEntry() }),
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
    outcomeUnknown: proposalOutcomeUnknown,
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
    outcomeUnknown: proposalOutcomeUnknown,
    onSuccess: refresh,
  });
}
