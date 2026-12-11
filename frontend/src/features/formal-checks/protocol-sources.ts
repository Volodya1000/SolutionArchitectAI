import { taskKeys } from '../../shared/api/queries/query-keys';
import { useQuery } from '@tanstack/react-query';
import { readCheckEvidenceSources } from '../../shared/api/resources/formal-checks';
import { useTaskScope } from '../../shared/api/scope/task-context';
import type { EvidenceDraft } from './evidence-state';

export function useProtocolSources(draft: EvidenceDraft) {
  const scope = useTaskScope();
  return useQuery({
    queryKey: taskKeys(scope.key).checkEvidenceSources(draft.versionId),
    queryFn: () => readCheckEvidenceSources(scope.taskId, draft.versionId),
    enabled: draft.versionId !== '',
    retry: false,
  });
}
