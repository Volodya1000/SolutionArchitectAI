import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { RepositoryHistory } from '../../shared/api/repository';
import { useTaskScope } from '../../shared/api/task-context';
import {
  publicationCommandSchema,
  publicationOperation,
  publicationResponseSchema,
  publicationUnknown,
  publishDraft,
  recoverPublication,
  terminalPublication,
  verifyPublicationHead,
  verifyPublicationResponse,
  verifySelectedDraft,
  PublicationPreflightError,
  type PublicationCommand,
  type PublicationResponse,
} from '../../shared/api/publications';
import { readStoredCommand, saveStoredCommand } from '../../shared/ui/stored-command';

export function usePublication(taskId: string, drafts: RepositoryHistory['drafts']) {
  const digestFor = (version: number) => {
    const digest = drafts.find((draft) => draft.version === version)?.model_digest;
    if (!digest)
      throw new PublicationPreflightError(
        'Неизменяемая редакция команды недоступна. Обновите историю.',
      );
    return digest;
  };
  const { key: scopeKey } = useTaskScope();
  const key = `repository-publication:${taskId}`;
  const client = useQueryClient();
  const [pending, setPending] = useState(() =>
    readStoredCommand(`${key}:pending`, publicationCommandSchema),
  );
  const [outcome, setOutcome] = useState(() =>
    readStoredCommand(`${key}:outcome`, publicationResponseSchema),
  );
  const clearPending = () => {
    saveStoredCommand(`${key}:pending`, null);
    setPending(null);
  };
  const finish = (command: PublicationCommand, incoming: PublicationResponse) => {
    verifyPublicationResponse(taskId, command, incoming);
    const active = readStoredCommand(`${key}:pending`, publicationCommandSchema);
    if (active && active.operation_id !== command.operation_id) return incoming;
    const previous = readStoredCommand(`${key}:outcome`, publicationResponseSchema);
    const value =
      previous?.operation_id === incoming.operation_id && terminalPublication(previous)
        ? previous
        : incoming;
    saveStoredCommand(`${key}:outcome`, value);
    setOutcome(value);
    if (terminalPublication(value)) {
      clearPending();
      void client.invalidateQueries({ queryKey: [...scopeKey, 'architecture-status', taskId] });
      void client.invalidateQueries({ queryKey: [...scopeKey, 'diagram-sources', taskId] });
      void client.invalidateQueries({ queryKey: [...scopeKey, 'repository-history'] });
    }
    return value;
  };
  const mutation = useMutation({
    retry: false,
    mutationFn: async ({ command, recover }: { command: PublicationCommand; recover: boolean }) => {
      try {
        if (!recover) await verifyPublicationHead(taskId, command);
        await verifySelectedDraft(taskId, command.draft_version, digestFor(command.draft_version));
        if (recover) return finish(command, await recoverPublication(taskId, command));
        saveStoredCommand(`${key}:pending`, command);
        setPending(command);
        saveStoredCommand(`${key}:outcome`, null);
        setOutcome(null);
        return finish(command, await publishDraft(taskId, command));
      } catch (error) {
        if (!publicationUnknown(error) && !(recover && error instanceof PublicationPreflightError))
          clearPending();
        throw error;
      }
    },
  });
  const operation = useQuery({
    queryKey: [...scopeKey, 'publication-operation', taskId, pending?.operation_id],
    enabled: Boolean(pending) && !mutation.isPending,
    retry: false,
    queryFn: async () => {
      if (!pending) return null;
      await verifySelectedDraft(taskId, pending.draft_version, digestFor(pending.draft_version));
      return finish(pending, await publicationOperation(taskId, pending.operation_id));
    },
    refetchInterval: (query) => {
      const value = query.state.data;
      return value &&
        'outcome' in value &&
        value.outcome === 'pending' &&
        value.recovery_status !== 'reconciliation_required'
        ? 750
        : false;
    },
  });
  return { pending, outcome, mutation, operation };
}
