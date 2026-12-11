import { useQuery } from '@tanstack/react-query';
import { taskKeys } from './query-keys';
import { readSketch } from '../resources/sketches';
import { useTaskScope } from '../scope/task-context';

export function useSavedSketch(taskId: string, sketchId: string) {
  const { key: scopeKey } = useTaskScope();
  return useQuery({
    queryKey: taskKeys(scopeKey).sketch(taskId, sketchId),
    queryFn: () => readSketch(taskId, sketchId),
    staleTime: Infinity,
    retry: false,
  });
}
