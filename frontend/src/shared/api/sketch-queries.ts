import { useQuery } from '@tanstack/react-query';
import { taskKeys } from './query-keys';
import { readSketch } from './sketches';
import { useTaskScope } from './task-context';

export function useSavedSketch(taskId: string, sketchId: string) {
  const { key: scopeKey } = useTaskScope();
  return useQuery({
    queryKey: taskKeys(scopeKey).sketch(taskId, sketchId),
    queryFn: () => readSketch(taskId, sketchId),
    staleTime: Infinity,
    retry: false,
  });
}
