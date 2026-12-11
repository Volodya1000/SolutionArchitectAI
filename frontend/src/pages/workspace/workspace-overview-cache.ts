import { useQueryClient } from '@tanstack/react-query';
import { useSyncExternalStore } from 'react';
import { useSearchParams } from 'react-router';
import { type TaskOverviewData } from '../../shared/api/resources/overview';
import { taskKeys } from '../../shared/api/queries/query-keys';
import { useTaskScope } from '../../shared/api/scope/task-context';

export function useWorkspaceContext() {
  const { key } = useTaskScope();
  const overviewKey = taskKeys(key).overview();
  const client = useQueryClient();
  const [search] = useSearchParams();
  const run = search.get('run');
  const cached = useSyncExternalStore(
    (listener) => client.getQueryCache().subscribe(listener),
    () => client.getQueryData<TaskOverviewData>([...overviewKey, run]),
    () => undefined,
  );
  return {
    projectName: cached?.project.title ?? 'Локальный проект',
    runId: run ?? cached?.selected_analysis?.id,
  };
}
