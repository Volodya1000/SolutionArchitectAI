import {
  useInfiniteQuery,
  useQuery,
  useQueryClient,
  type InfiniteData,
  type QueryClient,
} from '@tanstack/react-query';
import { useEffect } from 'react';
import {
  extractionActive,
  extractionSummarySchema,
  useExtractionApi,
  type Extraction,
  type ExtractionPage,
  type ExtractionSummary,
} from '../resources/extractions';
import { taskKeys } from './query-keys';
import { scopeKey } from '../scope/task-address';
import { useTaskScope } from '../scope/task-context';

export const extractionHistoryKey = taskKeys(scopeKey).extractionHistory();
export const extractionStatusKey = (id: string, key: readonly unknown[] = scopeKey) =>
  taskKeys(key).extractionStatus(id);

export function useExtractionHistory() {
  const { key: scopeKey } = useTaskScope();
  const { extractionHistory } = useExtractionApi();
  const extractionHistoryKey = taskKeys(scopeKey).extractionHistory();
  const history = useInfiniteQuery({
    queryKey: extractionHistoryKey,
    queryFn: ({ pageParam }) => extractionHistory(pageParam),
    initialPageParam: 0,
    getNextPageParam: (last, _pages, offset) =>
      last.has_more ? offset + last.items.length : undefined,
  });
  return { history, runs: history.data?.pages.flatMap((page) => page.items) ?? [] };
}

export function useExtractionStatus(id: string, initial?: ExtractionSummary) {
  const { key: scopeKey } = useTaskScope();
  const client = useQueryClient();
  const { readExtractionStatus } = useExtractionApi();
  const status = useQuery({
    queryKey: extractionStatusKey(id, scopeKey),
    queryFn: () => readExtractionStatus(id),
    initialData: initial,
    refetchInterval: (query) =>
      query.state.data &&
      (extractionActive(query.state.data) || query.state.data.status === 'waiting_input')
        ? 1000
        : false,
  });
  const { data, isFetchedAfterMount } = status;
  useEffect(() => {
    if (!isFetchedAfterMount || !initial || !data || initial.status === data.status) return;
    // The comparison and selector read the paged history, not the polled detail.
    updateHistory(client, data, scopeKey);
  }, [client, data, initial, isFetchedAfterMount, scopeKey]);
  return status;
}

function updateHistory(client: QueryClient, summary: ExtractionSummary, key: readonly unknown[]) {
  client.setQueryData<InfiniteData<ExtractionPage, number>>(
    taskKeys(key).extractionHistory(),
    (old) =>
      old && {
        ...old,
        pages: old.pages.map((page) => ({
          ...page,
          items: page.items.map((item) => (item.id === summary.id ? summary : item)),
        })),
      },
  );
}

export function recordExtraction(
  client: QueryClient,
  run: Extraction,
  key: readonly unknown[] = scopeKey,
) {
  const scopeKey = key;
  const extractionHistoryKey = taskKeys(scopeKey).extractionHistory();
  const summary = extractionSummarySchema.parse(run);
  client.setQueryData(extractionStatusKey(run.id, scopeKey), summary);
  if (!extractionActive(run)) client.setQueryData(taskKeys(scopeKey).extraction(run.id), run);
  updateHistory(client, summary, scopeKey);
  void client.invalidateQueries({ queryKey: extractionHistoryKey });
  void client.invalidateQueries({ queryKey: taskKeys(scopeKey).overview() });
}
