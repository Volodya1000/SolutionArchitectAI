import { ApiError } from '../errors/api-error';
import { sendRequest } from '../transport/client';
import type { DiagramSource } from './diagrams';
import { zApiFailure } from '../generated/zod.gen';

export async function exportModelTable(
  taskId: string,
  source: DiagramSource,
  artifact: 'data' | 'interactions',
): Promise<Blob> {
  const response = await sendRequest(`/tasks/${taskId}/model-${artifact}/export`, {
    method: 'POST',
    body: JSON.stringify(source),
  });
  if (!response.ok) {
    const error = zApiFailure.safeParse(await response.json().catch(() => null));
    throw new ApiError(
      response.status,
      error.success ? error.data.code : null,
      'Не удалось скачать таблицу выбранной редакции.',
    );
  }
  const mediaType = response.headers.get('Content-Type')?.split(';', 1)[0]?.trim().toLowerCase();
  if (mediaType !== 'text/html') throw new Error('Сервер вернул неизвестный формат таблицы.');
  return response.blob();
}
