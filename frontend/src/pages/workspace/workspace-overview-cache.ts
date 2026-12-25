import { matchQuery, notifyManager, useQueryClient } from '@tanstack/react-query';
import { useCallback, useMemo, useSyncExternalStore } from 'react';
import { useSearchParams } from 'react-router';
import { type TaskOverviewData } from '../../shared/api/resources/overview';
import { taskKeys } from '../../shared/api/queries/query-keys';
import { useTaskScope } from '../../shared/api/scope/task-context';

export function useWorkspaceContext() {
  const { key } = useTaskScope();
  const client = useQueryClient();
  const [search] = useSearchParams();
  const run = search.get('run');
  const queryKey = useMemo(() => [...taskKeys(key).overview(), run], [key, run]);
  const subscribe = useCallback(
    (listener: () => void) => {
      // A panel can create the overview query while React is still rendering it.
      const notify = notifyManager.batchCalls(listener);
      return client.getQueryCache().subscribe(({ query }) => {
        if (matchQuery({ queryKey, exact: true }, query)) notify();
      });
    },
    [client, queryKey],
  );
  const cached = useSyncExternalStore(
    subscribe,
    () => client.getQueryData<TaskOverviewData>(queryKey),
    () => undefined,
  );
  return {
    projectName: cached?.project.title ?? 'Локальный проект',
    runId: run ?? cached?.selected_analysis?.id,
  };
}
