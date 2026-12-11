import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useTaskScope } from '../../shared/api/task-context';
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
} from '../../shared/api/proposals';
import { readStoredCommand, saveStoredCommand } from './pending-command';
import { proposalProgressKey } from './use-proposal-queries';

function useProposalRefresh(taskId: string) {
  const { key: scopeKey } = useTaskScope();
  const client = useQueryClient();
  return async ({ proposal_id, chat_id, parent_proposal_id }: ProposalReceipt) => {
    await Promise.all([
      client.invalidateQueries({ queryKey: [...scopeKey, 'proposal-index'] }),
      client.invalidateQueries({ queryKey: [...scopeKey, 'architecture-entry'] }),
      client.invalidateQueries({ queryKey: [...scopeKey, 'chat', chat_id] }),
      client.invalidateQueries({ queryKey: [...scopeKey, 'proposal-messages', taskId, chat_id] }),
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
  const [pending, setPending] = useState(() => readStoredCommand(key, startProposalSchema));
  const refresh = useProposalRefresh(taskId);
  const mutation = useMutation({
    retry: false,
    mutationFn: async (command: StartProposal) => {
      saveStoredCommand(key, command);
      setPending(command);
      try {
        const proposal = await startProposal(taskId, chatId, command);
        saveStoredCommand(key, null);
        setPending(null);
        return proposal;
      } catch (error) {
        if (!proposalOutcomeUnknown(error)) {
          saveStoredCommand(key, null);
          setPending(null);
        }
        throw error;
      }
    },
    onSuccess: refresh,
  });
  return { pending, mutation };
}

export const proposalCommandKey = (
  taskId: string,
  chatId: string,
  parentId: string | null = null,
  sourceSketchId?: string,
) => `pending-proposal:${taskId}:${chatId}:${parentId ?? sourceSketchId ?? 'new'}`;

export function useProposalDecision(progress: ProposalProgress, taskId: string) {
  const key = `pending-proposal-decision:${taskId}:${progress.proposal_id}`;
  const [pending, setPending] = useState(() =>
    readStoredCommand(key, pendingProposalDecisionSchema),
  );
  const refresh = useProposalRefresh(taskId);
  const mutation = useMutation({
    retry: false,
    mutationFn: async (decision: PendingProposalDecision) => {
      saveStoredCommand(key, decision);
      setPending(decision);
      try {
        const value = await decideProposal(taskId, progress.proposal_id, decision);
        saveStoredCommand(key, null);
        setPending(null);
        return value;
      } catch (error) {
        if (!proposalOutcomeUnknown(error)) {
          saveStoredCommand(key, null);
          setPending(null);
        }
        throw error;
      }
    },
    onSuccess: refresh,
  });
  return { pending, mutation };
}
