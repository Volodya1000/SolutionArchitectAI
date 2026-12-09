import { useMutation, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useTaskScope } from '../../shared/api/task-context';
import { ApiError } from '../../shared/api/api-error';
import {
  type Extraction,
  type ExtractionCommand,
  useExtractionApi,
} from '../../shared/api/extractions';
import { useSavedWork } from './saved-work';

export function useAnalysisCommand(onSuccess: (run: Extraction) => Promise<void>) {
  const { extractionCommand } = useSavedWork();
  const { key: scopeKey } = useTaskScope();
  const { readExtractionOperation, startExtraction } = useExtractionApi();
  const [pending, setPending] = useState(extractionCommand.read);
  const [recoveredRun, setRecoveredRun] = useState<Extraction | null>(null);
  const recovery = useQuery({
    queryKey: [...scopeKey, 'extraction-operation', pending?.operation_id],
    enabled: pending !== null,
    retry: false,
    queryFn: async () => {
      if (!pending) return null;
      const run = await readExtractionOperation(pending.operation_id);
      if (run) {
        extractionCommand.clear(pending.operation_id);
        setRecoveredRun(run);
        setPending(null);
      }
      return run;
    },
  });
  const start = useMutation({
    retry: false,
    mutationFn: async (command: ExtractionCommand) => {
      const saved = extractionCommand.read();
      if (saved?.operation_id === command.operation_id) {
        const run = await readExtractionOperation(saved.operation_id);
        if (run) return run;
      }
      extractionCommand.save(command);
      try {
        return await startExtraction(command);
      } catch (error) {
        if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
          extractionCommand.clear(command.operation_id);
          setPending(null);
        }
        throw error;
      }
    },
    onSuccess: async (run, command) => {
      extractionCommand.clear(command.operation_id);
      setPending(null);
      await onSuccess(run);
    },
  });
  function submit(
    selected: ReadonlySet<string>,
    scope: string,
    newHistory = false,
    historyId: string | null = null,
  ) {
    setRecoveredRun(null);
    const saved = recovery.data ? null : pending;
    const command = saved ?? {
      operation_id: crypto.randomUUID(),
      version_ids: [...selected].sort(),
      analysis_scope: scope.trim(),
      answer_history_mode: newHistory ? ('new' as const) : ('reuse' as const),
      answer_history_id: newHistory ? null : historyId,
    };
    setPending(command);
    start.mutate(command);
  }
  return { pending, recovery: { ...recovery, data: recovery.data ?? recoveredRun }, start, submit };
}
