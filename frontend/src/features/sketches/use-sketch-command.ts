import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { taskKeys } from '../../shared/api/query-keys';
import {
  createSketch,
  listSketches,
  sketchCommandSchema,
  sketchOutcomeUnknown,
  type SketchCommand,
  type SketchView,
} from '../../shared/api/sketches';
import { useTaskScope } from '../../shared/api/task-context';
import { useCommandMutation } from '../../shared/hooks/use-command-mutation';

export const sketchCommandKey = (taskId: string, chatId: string, parentId = 'new') =>
  `pending-sketch:${taskId}:${chatId}:${parentId}`;

export function useSketchIndex(taskId: string, chatId: string, enabled = true) {
  const { key: scopeKey } = useTaskScope();
  const client = useQueryClient();
  const query = useQuery({
    queryKey: taskKeys(scopeKey).sketches(taskId, chatId),
    queryFn: () => listSketches(taskId, chatId),
    enabled,
    retry: false,
  });
  useEffect(() => {
    for (const sketch of query.data ?? [])
      client.setQueryData(taskKeys(scopeKey).sketch(taskId, sketch.sketch_id), sketch);
  }, [query.data, client, scopeKey, taskId]);
  return query;
}

export function useSketchCommand(taskId: string, chatId: string, parentId?: string) {
  const { key: scopeKey } = useTaskScope();
  const client = useQueryClient();
  const key = sketchCommandKey(taskId, chatId, parentId);
  const controller = useRef<AbortController | null>(null);
  const [stopped, setStopped] = useState(false);
  const { pending, mutation } = useCommandMutation({
    key,
    schema: sketchCommandSchema,
    outcomeUnknown: sketchOutcomeUnknown,
    execute: async (command: SketchCommand) => {
      setStopped(false);
      const request = new AbortController();
      controller.current = request;
      try {
        return await createSketch(taskId, chatId, command, request.signal);
      } finally {
        controller.current = null;
      }
    },
    onSuccess: async (sketch) => {
      client.setQueryData(taskKeys(scopeKey).sketch(taskId, sketch.sketch_id), sketch);
      client.setQueryData<SketchView[]>(
        taskKeys(scopeKey).sketches(taskId, chatId),
        (current = []) => [
          ...current.filter((saved) => saved.sketch_id !== sketch.sketch_id),
          sketch,
        ],
      );
      await Promise.all([
        client.invalidateQueries({ queryKey: taskKeys(scopeKey).sketches(taskId, chatId) }),
        client.invalidateQueries({ queryKey: taskKeys(scopeKey).chat(chatId) }),
      ]);
    },
    onError: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: taskKeys(scopeKey).sketches(taskId, chatId) }),
        client.invalidateQueries({ queryKey: taskKeys(scopeKey).chat(chatId) }),
      ]);
    },
  });
  const cancel = () => {
    setStopped(true);
    controller.current?.abort();
  };
  return { pending, mutation, stopped, cancel };
}
