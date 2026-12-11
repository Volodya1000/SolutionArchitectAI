import { z } from 'zod';
import { ApiError } from '../errors/api-error';
import { resourceRequest } from '../transport/resource-client';
import {
  zArchitectureCatalog,
  zCatalogObject,
  zDraftView,
  zImportAnalysis,
  zImportCatalog,
  zProposalIndexItem,
} from '../generated/zod.gen';

export const catalogSchema = zArchitectureCatalog.strict().extend({
  objects: z.array(zCatalogObject.strict()).min(1).max(200),
});
export type ArchitectureCatalog = z.infer<typeof catalogSchema>;
export type DraftView = z.infer<typeof zDraftView>;
export const entryCommandSchema = z.discriminatedUnion('kind', [
  z.object({ kind: z.literal('analysis'), body: zImportAnalysis }),
  z.object({ kind: z.literal('catalog'), body: zImportCatalog }),
]);
export type EntryCommand = z.infer<typeof entryCommandSchema>;
export type ProposalIndexItem = z.infer<typeof zProposalIndexItem>;
export const proposalIndex = (taskId: string) =>
  resourceRequest(`/tasks/${taskId}/proposals`, z.array(zProposalIndexItem));
export async function architectureDraft(taskId: string): Promise<DraftView | null> {
  try {
    return await resourceRequest(`/tasks/${taskId}/architecture-draft`, zDraftView);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}
export const importArchitectureBasis = (taskId: string, command: EntryCommand) =>
  resourceRequest(
    `/tasks/${taskId}/architecture-draft/import-${command.kind === 'analysis' ? 'analysis' : 'catalog'}`,
    zDraftView,
    { method: 'POST', body: JSON.stringify(command.body) },
  );

export function entryError(error: unknown): string {
  if (!(error instanceof ApiError))
    return 'Не удалось подтвердить результат. Повторите прежнюю команду.';
  const messages: Record<string, string> = {
    analysis_version_conflict:
      'Выбранный цикл анализа изменился или ещё не завершён. Откройте анализ и подтвердите завершённый цикл.',
    draft_version_conflict:
      'Редакция черновика изменилась. Обновите основание и подтвердите новую редакцию.',
    catalog_invalid:
      'Каталог не прошёл структурную проверку. Проверьте уникальность ID, владельцев и ссылки на объекты.',
    catalog_not_empty:
      'В модели уже есть каталог или виды. Обновите основание и используйте существующий вид.',
    operation_conflict:
      'Этот ключ команды уже использован для другого содержимого. Откройте сохранённый результат.',
    source_pin_unverifiable:
      'Источник анализа недоступен или не прошёл проверку. Восстановите исходную версию документа.',
  };
  return (
    messages[error.code ?? ''] ??
    'Не удалось подготовить основание. Проверьте доступ и обновите данные.'
  );
}
