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
    'Не удалось привязать решение к вашему сообщению. Проверьте формулировку в вопросе или уточните решение здесь.',
  assumption_support_missing:
    'Напишите, что вы временно принимаете, кто и как это проверит, в чём риск и как его снизить. Предложение ассистента само по себе не считается вашим решением.',
  assumption_support_missing_owner:
    'Не найдено имя ответственного в ваших словах. Укажите, кто проверит допущение и когда.',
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
  const reviewReason = explainEvidence(code);
  if (reviewReason) return reviewReason;
  if (code.startsWith('review_') && !messages[code])
    return 'Провайдер не подготовил предложение (' + code.slice(7) + '). Введённый текст сохранён.';
  return messages[code] ?? fallback;
}
function explainEvidence(code: string) {
  const match = /^(answer|assumption)_support_missing_(quote|latest|intent)$/u.exec(code);
  switch (match?.[2]) {
    case 'quote':
      return 'Модель сослалась на неточную цитату или чужую реплику. Ваш текст сохранён. Проверьте его в форме вопроса.';
    case 'latest':
      return 'Модель не связала решение с вашим последним сообщением. Укажите итоговое решение одним сообщением или перенесите его в вопрос.';
    case 'intent':
      return match[1] === 'assumption'
        ? 'Уточните, какое допущение принимаете и кто его проверит.'
        : 'Неясно, какой вариант вы выбрали. Напишите решение своими словами или перейдите к вопросу.';
    default:
      return null;
  }
}
