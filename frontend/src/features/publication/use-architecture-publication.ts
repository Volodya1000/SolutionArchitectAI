import { refreshArchitecture } from '../../shared/api/queries/architecture-cache';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useCallback, useEffect } from 'react';
import {
  publicationCommandSchema,
  publicationOperation,
  PublicationPreflightError,
  publicationResponseSchema,
  publicationUnknown,
  publishDraft,
  recoverPublication,
  terminalPublication,
  verifyPublicationHead,
  verifyPublicationResponse,
  type PublicationCommand,
  type PublicationResponse,
} from '../../shared/api/resources/publications';
import { taskKeys } from '../../shared/api/queries/query-keys';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { useStoredCommand } from '../../shared/hooks/use-stored-command';
import { saveStoredCommand } from '../../shared/storage/stored-command';

export function useArchitecturePublication(options: {
  taskId: string;
  storageKey: string;
  validate: (command: PublicationCommand, recovering: boolean) => Promise<void>;
}) {
  const { taskId, storageKey, validate } = options;
  const { key: scope } = useTaskScope();
  const client = useQueryClient();
  const { pending, store } = useStoredCommand(`${storageKey}:pending`, publicationCommandSchema);
  const { pending: outcome, store: outcomes } = useStoredCommand(
    `${storageKey}:outcome`,
    publicationResponseSchema,
  );
  const finish = useCallback(
    (command: PublicationCommand, incoming: PublicationResponse) => {
      verifyPublicationResponse(taskId, command, incoming);
      if (store.read()?.operation_id !== command.operation_id) return;
      const previous = outcomes.read();
      const value =
        previous?.operation_id === incoming.operation_id && terminalPublication(previous)
          ? previous
          : incoming;
      if (JSON.stringify(previous) !== JSON.stringify(value)) outcomes.save(value);
      if (!terminalPublication(value)) return;
      store.clear(command.operation_id);
      void refreshArchitecture(client, scope, taskId);
    },
    [client, outcomes, scope, store, taskId],
  );
  const mutation = useMutation({
    retry: false,
    mutationFn: async ({
      command: incoming,
      recover,
    }: {
      command: PublicationCommand;
      recover: boolean;
    }) => {
      const command = store.read() ?? incoming;
      try {
        if (!recover) await verifyPublicationHead(taskId, command);
        await validate(command, recover);
        store.save(command);
        if (!recover) saveStoredCommand(`${storageKey}:outcome`, null);
        const result = recover
          ? await recoverPublication(taskId, command)
          : await publishDraft(taskId, command);
        verifyPublicationResponse(taskId, command, result);
        return { command, result };
      } catch (error) {
        if (!publicationUnknown(error) && !(recover && error instanceof PublicationPreflightError))
          store.clear(command.operation_id);
        throw error;
      }
    },
    onSuccess: ({ command, result }) => finish(command, result),
  });
  const validation = useQuery({
    queryKey: [
      ...taskKeys(scope).publicationOperation(taskId, pending?.operation_id),
      'validation',
      storageKey,
    ],
    enabled: Boolean(pending) && !mutation.isPending,
    retry: false,
    queryFn: async () => {
      if (!pending) return false;
      await validate(pending, true);
      return true;
    },
  });
  const operation = useQuery({
    queryKey: taskKeys(scope).publicationOperation(taskId, pending?.operation_id),
    enabled: Boolean(pending) && validation.isSuccess && !mutation.isPending,
    retry: false,
    queryFn: () =>
      pending ? publicationOperation(taskId, pending.operation_id) : Promise.resolve(null),
    select: (result) => {
      if (pending && result) verifyPublicationResponse(taskId, pending, result);
      return result;
    },
    refetchInterval: (query) => {
      const value = query.state.data;
      return value?.outcome === 'pending' && value.recovery_status !== 'reconciliation_required'
        ? 750
        : false;
    },
  });
  useEffect(() => {
    if (pending && operation.data && validation.isSuccess && !mutation.isPending)
      finish(pending, operation.data);
  }, [finish, pending, operation.data, validation.isSuccess, mutation.isPending]);
  return {
    pending,
    outcome,
    mutation,
    operation: {
      ...operation,
      error: validation.error ?? operation.error,
      isError: validation.isError || operation.isError,
      isFetching: validation.isFetching || operation.isFetching,
    },
  };
}
