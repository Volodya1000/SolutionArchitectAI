import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { useTaskScope } from '../../shared/api/task-context';
import {
  createSketch,
  listSketches,
  readSketch,
  sketchCommandSchema,
  sketchOutcomeUnknown,
  type SketchCommand,
  type SketchView,
} from '../../shared/api/sketches';
import { readStoredCommand, saveStoredCommand } from '../../shared/ui/stored-command';

export const sketchCommandKey = (taskId: string, chatId: string, parentId = 'new') =>
  `pending-sketch:${taskId}:${chatId}:${parentId}`;

export function useSketchIndex(taskId: string, chatId: string, enabled = true) {
  const { key: scopeKey } = useTaskScope();
  const client = useQueryClient();
  return useQuery({
    queryKey: [...scopeKey, 'sketches', taskId, chatId],
    queryFn: async () => {
      const sketches = await listSketches(taskId, chatId);
      for (const sketch of sketches)
        client.setQueryData([...scopeKey, 'sketch', taskId, sketch.sketch_id], sketch);
      return sketches;
    },
    enabled,
    retry: false,
  });
}

export function useSavedSketch(taskId: string, sketchId: string) {
  const { key: scopeKey } = useTaskScope();
  return useQuery({
    queryKey: [...scopeKey, 'sketch', taskId, sketchId],
    queryFn: () => readSketch(taskId, sketchId),
    staleTime: Infinity,
    retry: false,
  });
}

export function useSketchCommand(taskId: string, chatId: string, parentId?: string) {
  const { key: scopeKey } = useTaskScope();
  const client = useQueryClient();
  const key = sketchCommandKey(taskId, chatId, parentId);
  const [pending, setPending] = useState(() => readStoredCommand(key, sketchCommandSchema));
  const controller = useRef<AbortController | null>(null);
  const [stopped, setStopped] = useState(false);
  const mutation = useMutation({
    retry: false,
    mutationFn: async (command: SketchCommand) => {
      saveStoredCommand(key, command);
      setPending(command);
      setStopped(false);
      const request = new AbortController();
      controller.current = request;
      try {
        const sketch = await createSketch(taskId, chatId, command, request.signal);
        saveStoredCommand(key, null);
        setPending(null);
        return sketch;
      } catch (error) {
        if (!sketchOutcomeUnknown(error)) {
          saveStoredCommand(key, null);
          setPending(null);
        }
        throw error;
      } finally {
        controller.current = null;
      }
    },
    onSuccess: async (sketch) => {
      client.setQueryData([...scopeKey, 'sketch', taskId, sketch.sketch_id], sketch);
      client.setQueryData<SketchView[]>(
        [...scopeKey, 'sketches', taskId, chatId],
        (current = []) => [
          ...current.filter((saved) => saved.sketch_id !== sketch.sketch_id),
          sketch,
        ],
      );
      await Promise.all([
        client.invalidateQueries({ queryKey: [...scopeKey, 'sketches', taskId, chatId] }),
        client.invalidateQueries({ queryKey: [...scopeKey, 'chat', chatId] }),
      ]);
    },
    onError: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: [...scopeKey, 'sketches', taskId, chatId] }),
        client.invalidateQueries({ queryKey: [...scopeKey, 'chat', chatId] }),
      ]);
    },
  });
  const cancel = () => {
    setStopped(true);
    controller.current?.abort();
  };
  return { pending, mutation, stopped, cancel };
}
