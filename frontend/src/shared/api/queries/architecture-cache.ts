import type { QueryClient } from '@tanstack/react-query';
import { taskKeys } from './query-keys';

export async function refreshArchitecture(
  client: QueryClient,
  scope: readonly unknown[],
  taskId: string,
): Promise<void> {
  const keys = taskKeys(scope);
  await Promise.all(
    [
      keys.architectureStatus(taskId),
      keys.diagramSources(taskId),
      keys.repositoryHistory(),
      keys.architectureEntry(),
      keys.overview(),
      keys.formalCheckJournals(),
    ].map((queryKey) => client.invalidateQueries({ queryKey })),
  );
}
