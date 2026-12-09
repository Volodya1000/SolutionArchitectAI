import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import {
  entryCommandSchema,
  importArchitectureBasis,
  type EntryCommand,
} from '../../shared/api/architecture-entry';
import { proposalOutcomeUnknown } from '../../shared/api/proposals';
import { useTaskScope } from '../../shared/api/task-context';
import { sessionStore } from '../../shared/ui/session-storage';

function storedCommand(key: string): EntryCommand | null {
  const value = sessionStore.get(key);
  if (!value) return null;
  try {
    return entryCommandSchema.parse(JSON.parse(value));
  } catch {
    sessionStore.remove(key);
    return null;
  }
}

export function useEntryCommand() {
  const { taskId, key } = useTaskScope();
  const storageKey = `pending-architecture-entry:${taskId}`;
  const [pending, setPending] = useState(() => storedCommand(storageKey));
  const client = useQueryClient();
  const mutation = useMutation({
    retry: false,
    mutationFn: async (command: EntryCommand) => {
      sessionStore.set(storageKey, JSON.stringify(command));
      setPending(command);
      try {
        const result = await importArchitectureBasis(taskId, command);
        sessionStore.remove(storageKey);
        setPending(null);
        return result;
      } catch (error) {
        if (!proposalOutcomeUnknown(error)) {
          sessionStore.remove(storageKey);
          setPending(null);
        }
        throw error;
      }
    },
    onSuccess: async (draft) => {
      client.setQueryData([...key, 'architecture-entry'], draft);
      await client.invalidateQueries({ queryKey: [...key, 'proposal-choices'] });
      await client.invalidateQueries({ queryKey: [...key, 'overview'] });
    },
  });
  return { mutation, pending, blocked: mutation.isPending || Boolean(pending) };
}
