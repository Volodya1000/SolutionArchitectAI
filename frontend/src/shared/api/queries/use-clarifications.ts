import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect } from 'react';
import { announceClarificationChange, useClarificationSync } from './clarification-sync';
import { useClarificationApi } from '../resources/clarifications';
import { type ExtractionSummary } from '../resources/extractions';
import { scopeKey } from '../scope/task-address';
import { useTaskScope } from '../scope/task-context';

export const clarificationKey = (run: string, key: readonly unknown[] = scopeKey) => [
  ...key,
  'clarifications',
  run,
];
export function useClarifications(
  run: string,
  enabled = true,
  status?: ExtractionSummary['status'],
) {
  const { key: scopeKey } = useTaskScope();
  const { readClarifications } = useClarificationApi();
  useClarificationSync();
  const client = useQueryClient();
  useEffect(() => {
    if (
      !enabled ||
      !status ||
      !['waiting_input', 'completed', 'failed', 'cancelled'].includes(status)
    )
      return;
    let current = true;
    const filter = { queryKey: clarificationKey(run, scopeKey), exact: true };
    // A request started while running may still contain the pre-review snapshot.
    void client.cancelQueries(filter).then(() => {
      if (current) return client.invalidateQueries(filter);
    });
    return () => {
      current = false;
    };
  }, [client, run, enabled, status, scopeKey]);
  return useQuery({
    queryKey: clarificationKey(run, scopeKey),
    queryFn: () => readClarifications(run),
    enabled,
    retry: false,
    refetchInterval: (query) => (query.state.data?.resume_pending ? 2000 : false),
    refetchOnWindowFocus: 'always',
  });
}
export function useInvalidateClarifications() {
  const { key: scopeKey } = useTaskScope();
  const client = useQueryClient();
  return async () => {
    await client.invalidateQueries({ queryKey: scopeKey });
    announceClarificationChange(scopeKey);
  };
}
