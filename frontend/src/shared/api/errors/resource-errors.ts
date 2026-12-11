import { documentErrors } from './document-errors';
import { analysisErrors } from './analysis-errors';
import { clarificationErrors } from './clarification-errors';

const messages: Readonly<Record<string, string>> = {
  ...documentErrors,
  ...analysisErrors,
  ...clarificationErrors,
  operation_payload_changed:
    'Сохранённая команда содержит другое содержимое. Проверьте результат исходной операции.',
  stale_revision: 'Ревизия изменилась. Черновик сохранён; проверьте актуальное состояние.',
  operation_conflict: 'Идентификатор команды уже использован для другого содержимого.',
  not_found: 'Источник недоступен в этой задаче. Указанная версия не заменяется новой.',
  conflict: 'Операция с этим идентификатором уже использована для других данных.',
  access_denied: 'Источник не принадлежит этой задаче.',
};

export function errorText(
  code: string,
  fallback = 'Не удалось завершить операцию. Попробуйте ещё раз.',
): string {
  return messages[code] ?? fallback;
}
