import { useQueryClient } from '@tanstack/react-query';
import {
  entryCommandSchema,
  importArchitectureBasis,
  type EntryCommand,
} from '../../shared/api/architecture-entry';
import { proposalOutcomeUnknown } from '../../shared/api/proposals';
import { taskKeys } from '../../shared/api/query-keys';
import { useTaskScope } from '../../shared/api/task-context';
import { useCommandMutation } from '../../shared/hooks/use-command-mutation';
export function useEntryCommand() {
  const { taskId, key } = useTaskScope();
  const storageKey = `pending-architecture-entry:${taskId}`;
  const client = useQueryClient();
  const { pending, mutation } = useCommandMutation({
    key: storageKey,
    schema: entryCommandSchema,
    execute: (command: EntryCommand) => importArchitectureBasis(taskId, command),
    outcomeUnknown: proposalOutcomeUnknown,
    onSuccess: async (draft) => {
      client.setQueryData(taskKeys(key).architectureEntry(), draft);
      await client.invalidateQueries({ queryKey: taskKeys(key).proposalChoices() });
      await client.invalidateQueries({ queryKey: taskKeys(key).overview() });
    },
  });
  return { mutation, pending, blocked: mutation.isPending || Boolean(pending) };
}
