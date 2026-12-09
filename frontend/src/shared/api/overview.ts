import type { z } from 'zod';
import { scopeKey } from './client';
import { zTaskOverview } from './generated/zod.gen';
import { resourceRequest } from './resource-client';

export const taskOverviewSchema = zTaskOverview;
export type TaskOverviewData = z.infer<typeof taskOverviewSchema>;
export const overviewKey = [...scopeKey, 'overview'] as const;

export function readTaskOverview(
  runId?: string,
  taskId: string = scopeKey[3],
): Promise<TaskOverviewData> {
  const query = runId ? `?run_id=${encodeURIComponent(runId)}` : '';
  return resourceRequest(`/tasks/${taskId}/overview${query}`, taskOverviewSchema);
}
