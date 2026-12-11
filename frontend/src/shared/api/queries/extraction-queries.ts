import { queryOptions } from '@tanstack/react-query';
import { extractionsApi } from '../resources/extractions';
import type { TaskScope } from '../scope/task-context';
import { taskKeys } from './query-keys';

export const extractionOptions = (scope: TaskScope, id: string) =>
  queryOptions({
    queryKey: taskKeys(scope.key).extraction(id),
    queryFn: () => extractionsApi(scope).readExtraction(id),
    staleTime: 0,
  });
