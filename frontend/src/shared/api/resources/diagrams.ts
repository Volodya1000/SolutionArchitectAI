import { z } from 'zod';
import { request } from '../transport/client';
import { zDiagramChoice, zDiagramView, zDiagramViews, zModelView } from '../generated/zod.gen';
import type { DiagramCommand, DiagramSourceOutput, DiagramView } from '../generated/types.gen';
import { ApiError } from '../errors/api-error';

export type DiagramSource = DiagramSourceOutput;
export type { DiagramView };
export function latestDiagramSource(choices: readonly { source: DiagramSource }[] | undefined) {
  let newest: Extract<DiagramSource, { kind: 'draft' }> | undefined;
  for (const { source } of choices ?? []) {
    if (source.kind === 'draft' && (!newest || source.version > newest.version)) newest = source;
  }
  return newest ?? choices?.[0]?.source;
}

export const diagramSourceKey = (source: DiagramSource) =>
  source.kind === 'git' ? `git:${source.sha}` : `draft:${source.version}:${source.digest}`;
export type ModelView = z.infer<typeof zModelView>;
export const diagramRoot = (taskId: string) => `/tasks/${taskId}`;
export const diagramSources = (taskId: string) =>
  request(`${diagramRoot(taskId)}/diagram-sources`, z.array(zDiagramChoice));
export const diagramViews = (taskId: string, source: DiagramSource) =>
  request(`${diagramRoot(taskId)}/diagram-views`, zDiagramViews, {
    method: 'POST',
    body: JSON.stringify(source),
  });
export const readModelView = (
  taskId: string,
  source: DiagramSource,
  viewId: string,
  projection?: 'data' | 'interactions',
) =>
  request(`${diagramRoot(taskId)}/model-view`, zModelView, {
    method: 'POST',
    body: JSON.stringify({ source, view_id: viewId, projection }),
  });
export const createDiagram = (taskId: string, chatId: string, command: DiagramCommand) =>
  request(`${diagramRoot(taskId)}/chats/${chatId}/diagrams`, zDiagramView, {
    method: 'POST',
    body: JSON.stringify(command),
  });
export const diagramMessages = (taskId: string, chatId: string) =>
  request(`${diagramRoot(taskId)}/chats/${chatId}/diagrams`, z.array(z.uuid()));
export const readDiagram = (taskId: string, messageId: string) =>
  request(`${diagramRoot(taskId)}/diagrams/${messageId}`, zDiagramView);
export const diagramFile = (taskId: string, messageId: string, format: 'svg' | 'puml') =>
  `/api${diagramRoot(taskId)}/diagrams/${messageId}/files/${format}`;

const errors: Readonly<Record<string, string>> = {
  diagram_renderer_unavailable:
    'PlantUML недоступен или превысил время ожидания. Повторите запрос.',
  diagram_renderer_invalid: 'PlantUML вернул некорректное или небезопасное изображение.',
  diagram_invalid_model: 'Выбранный снимок структурно некорректен. Откройте корректную редакцию.',
  diagram_digest_mismatch: 'Digest снимка не совпадает. Схема не показана.',
  diagram_view_missing: 'Вид отсутствует в выбранной редакции.',
  diagram_too_large: 'Схема превышает допустимый размер.',
  diagram_renderer_too_large: 'SVG превышает допустимый размер.',
  permission_denied: 'Нет права сохранять сообщения в этом чате.',
  not_found: 'Редакция или чат недоступны для этой задачи. Текущая модель не подставляется.',
  diagram_scope_mismatch: 'Снимок относится к другой задаче.',
};

export function diagramError(error: unknown): string {
  if (!(error instanceof ApiError)) return 'Не удалось получить схему. Проверьте подключение.';
  return (
    errors[error.code ?? ''] ?? 'Схема недоступна. Повторите запрос или выберите другую редакцию.'
  );
}
