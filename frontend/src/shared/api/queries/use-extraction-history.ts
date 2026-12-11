import {
  useInfiniteQuery,
  useQuery,
  type InfiniteData,
  type QueryClient,
} from '@tanstack/react-query';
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
  const { readExtractionStatus } = useExtractionApi();
  return useQuery({
    queryKey: extractionStatusKey(id, scopeKey),
    queryFn: () => readExtractionStatus(id),
    initialData: initial,
    refetchInterval: (query) =>
      query.state.data &&
      (extractionActive(query.state.data) || query.state.data.status === 'waiting_input')
        ? 1000
        : false,
  });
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
  client.setQueryData<InfiniteData<ExtractionPage, number>>(extractionHistoryKey, (old) => {
    if (!old) return old;
    const pages = old.pages;
    return {
      pageParams: old.pageParams,
      pages: pages.map((page) => ({
        ...page,
        items: page.items.map((item) => (item.id === run.id ? summary : item)),
      })),
    };
  });
  void client.invalidateQueries({ queryKey: extractionHistoryKey });
  void client.invalidateQueries({ queryKey: taskKeys(scopeKey).overview() });
}
