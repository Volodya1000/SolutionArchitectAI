import { useQuery } from '@tanstack/react-query';
import { useEffect } from 'react';
import type { z } from 'zod';
import { commandOutcomeUnknown } from '../../../shared/api/errors/command-errors';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { useCommandMutation } from '../../../shared/hooks/use-command-mutation';

export function usePersistedCommand<C extends { operation_id: string }, R>(options: {
  key: string;
  schema: z.ZodType<C>;
  recover: (id: string) => Promise<R | null>;
  execute: (command: C) => Promise<R>;
  onSuccess: (result: R) => Promise<void>;
  onConflict?: () => Promise<void>;
}) {
  const { key: scopeKey } = useTaskScope();
  const { pending, store, mutation } = useCommandMutation({
    key: `${scopeKey.join(':')}:clarifications:${options.key}`,
    schema: options.schema,
    execute: async (command) => {
      // A failed lookup says nothing about the outcome of a previous write.
      const receipt = await options.recover(command.operation_id).catch((cause: unknown) => {
        throw new Error('Не удалось проверить результат операции. Команда сохранена.', { cause });
      });
      return receipt ?? options.execute(command);
    },
    outcomeUnknown: commandOutcomeUnknown,
    onSuccess: options.onSuccess,
    onError: async (error) => {
      if (!commandOutcomeUnknown(error)) await options.onConflict?.();
    },
  });
  const recovery = useQuery({
    queryKey: [...scopeKey, 'command', options.key, pending?.operation_id],
    queryFn: () => (pending ? options.recover(pending.operation_id) : Promise.resolve(null)),
    enabled: pending !== null && !mutation.isPending,
    retry: false,
  });
  useEffect(() => {
    if (!recovery.data || !pending || mutation.isPending) return;
    if (store.clear(pending.operation_id)) void options.onSuccess(recovery.data);
  }, [recovery.data, pending, mutation.isPending, store, options]);
  return { pending, recovery, mutation, submit: mutation.mutate };
}
