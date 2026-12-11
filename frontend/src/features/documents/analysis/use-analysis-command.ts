import { useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { commandOutcomeUnknown } from '../../../shared/api/errors/command-errors';
import {
  type Extraction,
  type ExtractionCommand,
  useExtractionApi,
} from '../../../shared/api/resources/extractions';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { useCommandMutation } from '../../../shared/hooks/use-command-mutation';
import { extractionCommandSchema } from '../saved-work';

export function useAnalysisCommand(onSuccess: (run: Extraction) => Promise<void>) {
  const { key: scopeKey } = useTaskScope();
  const { readExtractionOperation, startExtraction } = useExtractionApi();
  const {
    pending,
    store,
    mutation: start,
  } = useCommandMutation({
    key: `${scopeKey.join(':')}:documents:analysis`,
    schema: extractionCommandSchema,
    execute: async (command: ExtractionCommand) =>
      (await readExtractionOperation(command.operation_id)) ?? startExtraction(command),
    outcomeUnknown: commandOutcomeUnknown,
    onSuccess,
  });
  const [lastOperationId, setLastOperationId] = useState(pending?.operation_id);
  const recovery = useQuery({
    queryKey: [...scopeKey, 'extraction-operation', pending?.operation_id ?? lastOperationId],
    enabled: pending !== null && !start.isPending,
    retry: false,
    queryFn: () =>
      pending ? readExtractionOperation(pending.operation_id) : Promise.resolve(null),
  });
  useEffect(() => {
    if (!recovery.data || !pending || start.isPending) return;
    store.clear(pending.operation_id);
  }, [recovery.data, pending, store, start.isPending]);
  function submit(
    selected: ReadonlySet<string>,
    scope: string,
    newHistory = false,
    historyId: string | null = null,
  ) {
    const command =
      pending ??
      ({
        operation_id: crypto.randomUUID(),
        version_ids: [...selected].sort(),
        analysis_scope: scope.trim(),
        answer_history_mode: newHistory ? 'new' : 'reuse',
        answer_history_id: newHistory ? null : historyId,
      } satisfies ExtractionCommand);
    setLastOperationId(command.operation_id);
    start.mutate(command);
  }
  return { pending, recovery, start, submit };
}
