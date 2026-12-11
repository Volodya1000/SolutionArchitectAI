import { useMutation } from '@tanstack/react-query';
import type { z } from 'zod';
import { commandId, type StoredCommand } from '../storage/command-store';
import { useStoredCommand } from './use-stored-command';

export function useCommandMutation<C extends StoredCommand, R>(options: {
  key: string;
  schema: z.ZodType<C>;
  execute: (command: C) => Promise<R>;
  outcomeUnknown: (error: unknown) => boolean;
  onSuccess: (result: R) => Promise<unknown> | void;
  onError?: (error: Error) => Promise<unknown> | void;
  onSettled?: () => Promise<unknown> | void;
}) {
  const { pending, store } = useStoredCommand(options.key, options.schema);
  const mutation = useMutation({
    retry: false,
    mutationFn: async (incoming: C) => {
      // An unresolved command owns its ID and payload until its outcome is known.
      const command = store.read() ?? incoming;
      store.save(command);
      try {
        const result = await options.execute(command);
        store.clear(commandId(command));
        return result;
      } catch (error) {
        if (!options.outcomeUnknown(error)) store.clear(commandId(command));
        throw error;
      }
    },
    onSuccess: options.onSuccess,
    onSettled: () => options.onSettled?.(),
    onError: (error) => options.onError?.(error),
  });
  return { pending, store, mutation };
}
