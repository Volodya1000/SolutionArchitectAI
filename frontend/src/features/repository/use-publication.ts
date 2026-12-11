import { PublicationPreflightError, verifySelectedDraft } from '../../shared/api/publications';
import type { RepositoryHistory } from '../../shared/api/repository';
import { useArchitecturePublication } from '../publication';

export function usePublication(taskId: string, drafts: RepositoryHistory['drafts']) {
  return useArchitecturePublication({
    taskId,
    storageKey: `repository-publication:${taskId}`,
    validate: async (command, recovering) => {
      // Recovery uses the original journal even if the historical draft is no longer listed.
      if (recovering) return;
      const digest = drafts.find((draft) => draft.version === command.draft_version)?.model_digest;
      if (!digest)
        throw new PublicationPreflightError(
          'Неизменяемая редакция команды недоступна. Обновите историю.',
        );
      await verifySelectedDraft(taskId, command.draft_version, digest);
    },
  });
}
