import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { scopeKey } from '../../shared/api/client';
import {
  decideProposal,
  pendingProposalDecisionSchema,
  proposalOutcomeUnknown,
  startProposal,
  startProposalSchema,
  type PendingProposalDecision,
  type ProposalView,
  type StartProposal,
} from '../../shared/api/proposals';
import { readStoredCommand, saveStoredCommand } from './pending-command';

function useProposalRefresh(taskId: string, chatId: string) {
  const client = useQueryClient();
  return async (proposal: ProposalView) => {
    client.setQueryData([...scopeKey, 'proposal', taskId, proposal.proposal_id], proposal);
    await Promise.all([
      client.invalidateQueries({ queryKey: [...scopeKey, 'chat', chatId] }),
      client.invalidateQueries({ queryKey: [...scopeKey, 'proposal-messages', taskId, chatId] }),
    ]);
    if (proposal.parent_proposal_id)
      await client.invalidateQueries({
        queryKey: [...scopeKey, 'proposal', taskId, proposal.parent_proposal_id],
      });
  };
}

export function useProposalCommand(taskId: string, chatId: string, parentId: string | null = null) {
  const key = `pending-proposal:${taskId}:${chatId}:${parentId ?? 'new'}`;
  const [pending, setPending] = useState(() => readStoredCommand(key, startProposalSchema));
  const refresh = useProposalRefresh(taskId, chatId);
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

export function useProposalDecision(proposal: ProposalView, taskId: string) {
  const key = `pending-proposal-decision:${taskId}:${proposal.proposal_id}`;
  const [pending, setPending] = useState(() =>
    readStoredCommand(key, pendingProposalDecisionSchema),
  );
  const refresh = useProposalRefresh(taskId, proposal.chat_id);
  const mutation = useMutation({
    retry: false,
    mutationFn: async (decision: PendingProposalDecision) => {
      saveStoredCommand(key, decision);
      setPending(decision);
      try {
        const value = await decideProposal(taskId, proposal.proposal_id, decision);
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
