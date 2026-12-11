import { z } from 'zod';
import { resourceRequest } from '../transport/resource-client';
import type { DiagramSource } from './diagrams';
import { zModelData } from '../generated/zod.gen';

export type ModelData = z.infer<typeof zModelData>;
export type DataSetRow = ModelData['data_sets'][number];
export type DataFlowRow = ModelData['flows'][number];
export const readModelData = (taskId: string, source: DiagramSource) =>
  resourceRequest(`/tasks/${taskId}/model-data`, zModelData, {
    method: 'POST',
    body: JSON.stringify(source),
  });
