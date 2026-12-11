import { commandOutcomeUnknown } from '../../shared/api/errors/command-errors';
import { useQueryClient } from '@tanstack/react-query';
import {
  entryCommandSchema,
  importArchitectureBasis,
  type EntryCommand,
} from '../../shared/api/resources/architecture-entry';
import { taskKeys } from '../../shared/api/queries/query-keys';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { useCommandMutation } from '../../shared/hooks/use-command-mutation';
export function useEntryCommand() {
  const { taskId, key } = useTaskScope();
  const storageKey = `pending-architecture-entry:${taskId}`;
  const client = useQueryClient();
  const { pending, mutation } = useCommandMutation({
    key: storageKey,
    schema: entryCommandSchema,
    execute: (command: EntryCommand) => importArchitectureBasis(taskId, command),
    outcomeUnknown: commandOutcomeUnknown,
    onSuccess: async (draft) => {
      client.setQueryData(taskKeys(key).architectureEntry(), draft);
      await client.invalidateQueries({ queryKey: taskKeys(key).proposalChoices() });
      await client.invalidateQueries({ queryKey: taskKeys(key).overview() });
    },
  });
  return { mutation, pending, blocked: mutation.isPending || Boolean(pending) };
}
