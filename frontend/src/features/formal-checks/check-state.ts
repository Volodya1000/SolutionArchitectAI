import { diagramSourcesOptions } from '../../shared/api/queries/diagram-queries';
import { taskKeys } from '../../shared/api/queries/query-keys';
import { useEffect } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useSearchParams } from 'react-router';
import { z } from 'zod';
import {
  diagramSources,
  diagramSourceKey,
  type DiagramSource,
} from '../../shared/api/resources/diagrams';
import {
  readCheckJournal,
  readCheckRun,
  readCheckRuns,
  type CheckReceipt,
} from '../../shared/api/resources/formal-checks';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { decodeCheckSource } from './check-address';

function selectedSource(
  pin: string | null,
  runId: string | null,
  runSource: DiagramSource | undefined,
  choices: Awaited<ReturnType<typeof diagramSources>>,
) {
  if (pin !== null) return decodeCheckSource(pin);
  return runId ? runSource : choices[0]?.source;
}

export function useFormalChecks() {
  const scope = useTaskScope();
  const client = useQueryClient();
  const [search, setSearch] = useSearchParams();
  const pin = search.get('snapshot');
  const runId = search.get('checkRun');
  const invalidRun = runId !== null && !z.uuid().safeParse(runId).success;
  const sources = useQuery({
    ...diagramSourcesOptions(scope.key, scope.taskId),
  });
  const runs = useQuery({
    queryKey: taskKeys(scope.key).formalCheckRuns(),
    queryFn: () => readCheckRuns(scope.taskId),
    retry: false,
    refetchInterval: (query) =>
      query.state.data?.some((run) => run.status === 'queued') ? 1000 : false,
  });
  const run = useQuery({
    queryKey: taskKeys(scope.key).formalCheckRun(runId),
    queryFn: () => readCheckRun(scope.taskId, runId!),
    enabled: runId !== null && !invalidRun,
    retry: false,
    refetchInterval: (query) => (query.state.data?.status === 'queued' ? 1000 : false),
  });
  const source = selectedSource(pin, runId, run.data?.source, sources.data ?? []);
  const mismatch = Boolean(
    source && run.data && diagramSourceKey(source) !== diagramSourceKey(run.data.source),
  );
  const invalidSource = pin !== null && !source;
  const journal = useQuery({
    queryKey: taskKeys(scope.key).formalCheckJournal(source, runId),
    queryFn: () => readCheckJournal(scope.taskId, { source: source!, run_id: runId }),
    enabled: Boolean(source) && !invalidRun && !mismatch,
    retry: false,
    refetchInterval: (query) =>
      (query.state.data?.selected_run ?? query.state.data?.latest_run)?.status === 'queued'
        ? 1000
        : false,
  });
  const select = (values: Record<string, string | undefined>) => {
    const next = new URLSearchParams(search);
    if (source) next.set('snapshot', JSON.stringify(source));
    Object.entries(values).forEach(([key, value]) => {
      if (value === undefined) next.delete(key);
      else next.set(key, value);
    });
    setSearch(next);
  };
  useEffect(() => {
    if (pin !== null || !source) return;
    const next = new URLSearchParams(search);
    next.set('snapshot', JSON.stringify(source));
    setSearch(next, { replace: true });
  }, [pin, source, search, setSearch]);
  const refresh = () =>
    client.invalidateQueries({ queryKey: taskKeys(scope.key).formalCheckJournals() });
  const started = async (receipt: CheckReceipt) => {
    await client.invalidateQueries({ queryKey: taskKeys(scope.key).formalCheckRuns() });
    select({
      snapshot: JSON.stringify(receipt.source),
      checkRun: receipt.run_id,
      check: undefined,
      coverage: undefined,
      riskVerification: undefined,
    });
  };
  return {
    sources,
    runs,
    run,
    journal,
    source,
    search,
    runId,
    invalidRun,
    invalidSource,
    mismatch,
    select,
    refresh,
    started,
  };
}
