import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import {
  extractionRetrySchema,
  useExtractionRetryApi,
  retryDefinitelyRejected,
  type ExtractionRetryCommand,
} from '../../shared/api/extraction-retry';
import type { ExtractionSummary } from '../../shared/api/extractions';
import { useTaskScope } from '../../shared/api/task-context';
import { extractionStatusKey } from '../../shared/api/use-extraction-history';
import { readStoredCommand, saveStoredCommand } from '../../shared/ui/stored-command';

export function useExtractionRetry(runId: string, status: ExtractionSummary['status'] | undefined) {
  const scope = useTaskScope();
  const client = useQueryClient();
  const { retryExtraction, readRetryAvailability } = useExtractionRetryApi();
  const key = `extraction-retry:${scope.taskId}:${runId}`;
  const queryKey = [...scope.key, 'extraction-retry', runId];
  const [pending, setPending] = useState(() => readStoredCommand(key, extractionRetrySchema));
  const clear = (command: ExtractionRetryCommand) => {
    if (readStoredCommand(key, extractionRetrySchema)?.operation_id !== command.operation_id)
      return;
    saveStoredCommand(key, null);
    setPending(null);
  };
  const mutation = useMutation({
    retry: false,
    mutationFn: async (command: ExtractionRetryCommand) => {
      saveStoredCommand(key, command);
      setPending(command);
      try {
        const receipt = await retryExtraction(runId, command);
        clear(command);
        return receipt;
      } catch (error) {
        if (retryDefinitelyRejected(error)) clear(command);
        throw error;
      }
    },
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: extractionStatusKey(runId, scope.key), exact: true }),
        client.invalidateQueries({ queryKey: [...scope.key, 'extraction', runId], exact: true }),
        client.invalidateQueries({ queryKey: [...scope.key, 'extraction-history'] }),
        client.invalidateQueries({ queryKey: [...scope.key, 'overview'] }),
        client.invalidateQueries({ queryKey, exact: true }),
      ]);
    },
  });
  const availability = useQuery({
    queryKey,
    queryFn: () => readRetryAvailability(runId),
    enabled: status === 'failed' && !pending && !mutation.isPending,
    retry: false,
    staleTime: 0,
  });
  const submit = () => {
    const value = availability.data;
    if (mutation.isPending) return;
    if (pending) {
      mutation.mutate(pending);
      return;
    }
    if (!value?.eligible || availability.isFetching || availability.isError || mutation.isError)
      return;
    mutation.mutate({
      operation_id: crypto.randomUUID(),
      expected_requests: value.expected_requests,
    });
  };
  const refresh = () => {
    mutation.reset();
    void availability.refetch();
    void client.invalidateQueries({
      queryKey: extractionStatusKey(runId, scope.key),
      exact: true,
    });
  };
  return { pending, mutation, availability, submit, refresh };
}
