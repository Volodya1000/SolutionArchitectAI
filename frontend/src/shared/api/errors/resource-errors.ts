import { documentErrors } from './document-errors';
import { analysisErrors } from './analysis-errors';
import { clarificationErrors } from './clarification-errors';

const messages: Readonly<Record<string, string>> = {
  review_context_too_large:
    'Недостаточно входного контекста. Увеличьте input_limit облачного профиля и перезапустите приложение. Введённый текст сохранён.',
  review_schema_invalid:
    'Модель вернула неподходящую структуру предложения. Введённый текст сохранён.',
  review_json_invalid:
    'Модель вернула некорректный структурированный ответ. Введённый текст сохранён.',
  review_evidence_invalid:
    'Не удалось проверить основания предложения. Уточните основания; текст сохранён.',
  answer_support_missing:
    'Не удалось проверить цитаты и намерение для ответа. Уточните решение; текст сохранён.',
  assumption_support_missing:
    'Не удалось проверить основания допущения или ответственного. Уточните их; текст сохранён.',
  verification_evidence_missing:
    'Не удалось проверить доказательство и результат проверки. Уточните их; текст сохранён.',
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
  if (code.startsWith('review_') && !messages[code])
    return 'Провайдер не подготовил предложение (' + code.slice(7) + '). Введённый текст сохранён.';
  return messages[code] ?? fallback;
}
