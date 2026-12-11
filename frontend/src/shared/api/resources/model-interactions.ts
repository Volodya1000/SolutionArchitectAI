import { z } from 'zod';
import { resourceRequest } from '../transport/resource-client';
import { diagramSourceKey, type DiagramSource } from './diagrams';
import { zModelInteractions } from '../generated/zod.gen';
import { ApiError } from '../errors/api-error';

export type ModelInteractions = z.infer<typeof zModelInteractions>;
export type SystemRow = ModelInteractions['systems'][number];
export type InterfaceRow = ModelInteractions['interfaces'][number];
export type InteractionRow = ModelInteractions['interactions'][number];

export async function readModelInteractions(
  taskId: string,
  source: DiagramSource,
): Promise<ModelInteractions> {
  const result = await resourceRequest(`/tasks/${taskId}/model-interactions`, zModelInteractions, {
    method: 'POST',
    body: JSON.stringify(source),
  });
  if (result.task_id !== taskId)
    throw new ApiError(409, 'diagram_scope_mismatch', 'Снимок относится к другой задаче.');
  if (
    diagramSourceKey(result.source) !== diagramSourceKey(source) ||
    (source.kind === 'draft' && result.model_digest !== source.digest)
  )
    throw new ApiError(
      409,
      'diagram_digest_mismatch',
      'Редакция взаимодействий не совпадает с выбранным снимком.',
    );
  return result;
}
