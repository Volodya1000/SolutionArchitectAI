import type { DraftDiagramSourceOutput, ExportFile, ExportPinOutput } from '../generated/types.gen';
import { zApiFailure, zExportPreview } from '../generated/zod.gen';
import { ApiError } from '../errors/api-error';
import { request, sendRequest } from '../transport/client';
import { diagramError } from './diagrams';

export const previewExport = (taskId: string, draft: DraftDiagramSourceOutput) =>
  request(`/tasks/${taskId}/draft-export/preview`, zExportPreview, {
    method: 'POST',
    body: JSON.stringify(draft),
  });

const formats: Record<string, string> = {
  zip: 'application/zip',
  html: 'text/html',
  json: 'application/json',
  puml: 'text/plain',
  svg: 'image/svg+xml',
};

export async function downloadExport(pin: ExportPinOutput, file: ExportFile) {
  const response = await sendRequest(`/tasks/${pin.task_id}/draft-export/${file}`, {
    method: 'POST',
    body: JSON.stringify(pin),
  });
  if (!response.ok) {
    const reason = zApiFailure.safeParse(await response.json().catch(() => null));
    throw new ApiError(
      response.status,
      reason.success ? reason.data.code : null,
      'Ошибка выгрузки',
    );
  }
  const mime = response.headers.get('Content-Type')?.split(';')[0]?.trim().toLowerCase();
  if (!mime || mime !== formats[file.slice(file.lastIndexOf('.') + 1)])
    throw new Error('Неизвестный формат');
  return response.blob();
}

export function exportError(error: unknown) {
  if (!(error instanceof ApiError)) return 'Не удалось получить файлы. Проверьте подключение.';
  switch (error.code) {
    case 'export_changed':
      return 'Журнал проверок изменился. Обновите состав перед скачиванием.';
    case 'export_sensitive':
      return 'В редакции могут быть ключи доступа или внутренние пути. Проверьте содержимое.';
    case 'analysis_version_conflict':
    case 'source_pin_unverifiable':
      return 'Не удалось подтвердить версию анализа или источника. Проверьте выбранную редакцию.';
    case 'export_incomplete':
      return 'Для полного комплекта нужны виды потоков и вызовов.';
    default:
      return diagramError(error);
  }
}
