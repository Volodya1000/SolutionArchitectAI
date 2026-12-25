import { useQueries, useQuery } from '@tanstack/react-query';
import { documentVersionsOptions } from '../../shared/api/queries/document-queries';
import { extractionOptions } from '../../shared/api/queries/extraction-queries';
import { taskKeys } from '../../shared/api/queries/query-keys';
import type { MemoryEntry } from '../../shared/api/resources/decision-memory';
import type { DocumentVersion } from '../../shared/api/resources/documents';
import type { Extraction } from '../../shared/api/resources/extractions';
import { readTaskOverview, type TaskOverviewData } from '../../shared/api/resources/overview';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { allSources } from './decision-display';

export type DecisionBasis = {
  files: ReadonlyMap<string, DocumentVersion[]>;
  model?: Extraction | undefined;
  latest?: Extraction | undefined;
  selection?: TaskOverviewData['selected_analysis'] | undefined;
  currentVersion?: number | undefined;
};

function useAnalysis(id: string | null | undefined) {
  const scope = useTaskScope();
  const run = useQuery({
    ...extractionOptions(scope, id ?? ''),
    enabled: Boolean(id),
    retry: false,
  });
  return id && run.isSuccess && run.data.id === id ? run.data : undefined;
}

function fileIds(analysis: Extraction | undefined) {
  return (
    analysis?.requirements.flatMap((item) =>
      item.sources.flatMap((pin) =>
        pin.file_id && pin.status === 'verified' ? [pin.file_id] : [],
      ),
    ) ?? []
  );
}

function useCurrentTask(enabled: boolean) {
  const scope = useTaskScope();
  const overview = useQuery({
    queryKey: [...taskKeys(scope.key).overview(), null],
    queryFn: () => readTaskOverview(undefined, scope.taskId),
    enabled,
    staleTime: 0,
    retry: false,
  });
  return overview.isSuccess && overview.data.task.id === scope.taskId ? overview.data : null;
}

function comparableRun(selection: TaskOverviewData['selected_analysis']) {
  return selection?.status === 'completed' || selection?.status === 'waiting_input'
    ? selection.id
    : null;
}

function comparisonRuns(task: TaskOverviewData | null, version: number) {
  const current = task?.architecture;
  // Never apply the current model's analysis to a historical draft.
  if (!task || !current?.valid || current.draft_version !== version || !current.analysis_id)
    return { modelId: null, selection: null, latestId: null };
  const selection = current.selected_analysis_matches ? null : task.selected_analysis;
  return { modelId: current.analysis_id, selection, latestId: comparableRun(selection) };
}

// A task may have many decisions citing the same file. Read each file history once,
// without requesting its contents or guessing versions from names and timestamps.
export function useDecisionBasis(version: number, entries: MemoryEntry[]): DecisionBasis {
  const scope = useTaskScope();
  const task = useCurrentTask(entries.length > 0);
  const { modelId, selection, latestId } = comparisonRuns(task, version);
  const model = useAnalysis(modelId);
  const latest = useAnalysis(latestId !== modelId ? latestId : null);
  const ids = [
    ...new Set([
      ...entries.flatMap((entry) => allSources(entry).map((source) => source.document_id)),
      ...fileIds(model),
      ...fileIds(latest),
    ]),
  ];
  const histories = useQueries({
    queries: ids.map((fileId) => documentVersionsOptions(scope, fileId)),
  });
  const files = new Map<string, DocumentVersion[]>();
  ids.forEach((id, index) => {
    const history = histories[index];
    if (
      history?.isSuccess &&
      history.data.every((item) => item.task_id === scope.taskId && item.file_id === id)
    )
      files.set(id, history.data);
  });
  return { files, model, latest, selection, currentVersion: task?.architecture?.draft_version };
}
