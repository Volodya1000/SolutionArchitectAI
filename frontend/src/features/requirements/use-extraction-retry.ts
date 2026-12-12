import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  extractionRetrySchema,
  useExtractionRetryApi,
  retryDefinitelyRejected,
  type ExtractionRetryCommand,
  type SourceCorrection,
} from '../../shared/api/resources/extraction-retry';
import type { ExtractionSummary } from '../../shared/api/resources/extractions';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { extractionStatusKey } from '../../shared/api/queries/use-extraction-history';
import { useCommandMutation } from '../../shared/hooks/use-command-mutation';
import { taskKeys } from '../../shared/api/queries/query-keys';

export function useExtractionRetry(runId: string, status: ExtractionSummary['status'] | undefined) {
  const scope = useTaskScope();
  const client = useQueryClient();
  const { retryExtraction, readRetryAvailability } = useExtractionRetryApi();
  const key = `extraction-retry:${scope.taskId}:${runId}`;
  const queryKey = [...scope.key, 'extraction-retry', runId];
  const { pending, mutation } = useCommandMutation({
    key,
    schema: extractionRetrySchema,
    outcomeUnknown: (error) => !retryDefinitelyRejected(error),
    execute: (command: ExtractionRetryCommand) => retryExtraction(runId, command),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: extractionStatusKey(runId, scope.key), exact: true }),
        client.invalidateQueries({ queryKey: taskKeys(scope.key).extraction(runId), exact: true }),
        client.invalidateQueries({ queryKey: taskKeys(scope.key).extractionHistory() }),
        client.invalidateQueries({ queryKey: taskKeys(scope.key).overview() }),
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
  const submit = (sourceCorrection?: SourceCorrection) => {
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
      ...(sourceCorrection ? { source_correction: sourceCorrection } : {}),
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
