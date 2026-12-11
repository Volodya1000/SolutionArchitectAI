import type { z } from 'zod';
import { zTaskOverview } from '../generated/zod.gen';
import { taskKeys } from '../queries/query-keys';
import { resourceRequest } from '../transport/resource-client';
import { scopeKey } from '../scope/task-address';

export const taskOverviewSchema = zTaskOverview;
export type TaskOverviewData = z.infer<typeof taskOverviewSchema>;
export const overviewKey = taskKeys(scopeKey).overview();

export function readTaskOverview(
  runId?: string,
  taskId: string = scopeKey[3],
): Promise<TaskOverviewData> {
  const query = runId ? `?run_id=${encodeURIComponent(runId)}` : '';
  return resourceRequest(`/tasks/${taskId}/overview${query}`, taskOverviewSchema);
}
