import { verifySelectedDraft } from '../../../shared/api/resources/publications';
import { useArchitecturePublication } from '../../publication';

export function useProposalPublication(taskId: string, proposalId: string, acceptedDigest: string) {
  return useArchitecturePublication({
    taskId,
    storageKey: `proposal-publication:${taskId}:${proposalId}`,
    validate: (command) => verifySelectedDraft(taskId, command.draft_version, acceptedDigest),
  });
}
