import { z } from 'zod';
import { resourceRequest as request } from '../transport/resource-client';
import { ApiError } from '../errors/api-error';
import { zDocumentSketch, zSketchCommand, zSketchView } from '../generated/zod.gen';

export const sketchCommandSchema = zSketchCommand;
export type SketchCommand = z.infer<typeof sketchCommandSchema>;
export type SketchView = z.infer<typeof zSketchView>;
export type SketchKind = SketchView['kind'];

const root = (taskId: string) => `/tasks/${taskId}`;
export type DocumentSketch = z.infer<typeof zDocumentSketch>;
export async function previewDocument(
  taskId: string,
  versionId: string,
  kind: SketchKind,
  signal: AbortSignal,
) {
  const result = await request(
    `${root(taskId)}/document-versions/${versionId}/sketch?kind=${kind}`,
    zDocumentSketch,
    { method: 'POST', signal },
  );
  if (result.version_id !== versionId || result.graph.kind !== kind)
    throw new Error('Версия документа или вид эскиза изменились');
  return result;
}
export const listSketches = (taskId: string, chatId: string) =>
  request(`${root(taskId)}/chats/${chatId}/sketches`, z.array(zSketchView));
export const createSketch = (
  taskId: string,
  chatId: string,
  command: SketchCommand,
  signal: AbortSignal,
) =>
  request(`${root(taskId)}/chats/${chatId}/sketches`, zSketchView, {
    method: 'POST',
    body: JSON.stringify(command),
    signal,
  });
export const readSketch = (taskId: string, sketchId: string) =>
  request(`${root(taskId)}/sketches/${sketchId}`, zSketchView);
export const sketchFile = (taskId: string, sketchId: string, format: 'svg' | 'puml') =>
  `/api${root(taskId)}/sketches/${sketchId}/files/${format}`;

export const sketchKinds: Readonly<Record<SketchKind, string>> = {
  data_flow: 'Потоки данных',
  intersystem: 'Межсистемные взаимодействия',
};

const errors: Readonly<Record<string, string>> = {
  sketch_generation_failed: 'Не удалось подготовить эскиз. Запрос сохранён, повторите попытку.',
  sketch_json_invalid: 'Ответ ИИ не удалось прочитать. Повторите исходный запрос.',
  sketch_schema_invalid: 'Ответ ИИ не прошёл проверку связей и источников. Повторите запрос.',
  sketch_context_too_large:
    'Выбранный контекст слишком велик для модели. Уточните запрос или выберите другую редакцию.',
  sketch_deadline_exceeded: 'Время подготовки эскиза истекло. Запрос сохранён для повтора.',
  sketch_budget_exhausted: 'Бюджет подготовки эскиза исчерпан. Запрос сохранён для повтора.',
  sketch_digest_mismatch:
    'Контрольная сумма сохранённого эскиза не совпадает. Откройте другую редакцию.',
  sketch_invalid_graph: 'Ответ ИИ не прошёл проверку связей и источников. Повторите запрос.',
  sketch_scope_mismatch: 'Эскиз недоступен в этой задаче или обсуждении.',
  sketch_parent_mismatch: 'Правка не соответствует исходному эскизу. Откройте его снова.',
  sketch_snapshot_corrupt: 'Сохранённый эскиз повреждён. Исходная версия не заменяется новой.',
  sketch_base_changed: 'База эскиза изменилась. Подготовьте новый эскиз по текущей редакции.',
  diagram_renderer_unavailable: 'Сервис построения схем временно недоступен. Повторите запрос.',
  diagram_renderer_invalid: 'Сервис построения схем вернул некорректное изображение.',
  discussion_closed: 'Обсуждение завершено. Возобновите тему перед подготовкой эскиза.',
  operation_conflict:
    'Эта команда уже использована для другого запроса. Откройте сохранённый эскиз.',
  permission_denied: 'Нет права создавать эскизы в этом обсуждении.',
  not_found: 'Эскиз или выбранная редакция недоступны в этой задаче.',
};

export function sketchError(error: unknown): string {
  if (!(error instanceof ApiError))
    return 'Не удалось подтвердить результат. Проверьте подключение и повторите исходную команду.';
  if (error.status === 422)
    return 'Проверьте запрос и выбранную редакцию. Запрос должен содержать от 1 до 4 000 символов.';
  return errors[error.code ?? ''] ?? 'Не удалось получить эскиз. Запрос сохранён для повтора.';
}
