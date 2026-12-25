import { discussionDiagnostics } from '../../../shared/api/resources/proposals';
import { displayText } from '../../../shared/ui/content/display-text';

const causes: Readonly<Record<string, string>> = {
  missing_decision: 'В проекте не указано, к каким элементам относятся принятые решения.',
  disconnected_participant: 'Участник остался без обмена данными или роли в хранении.',
  dataset_fields: 'Название поля не найдено в цитате из указанного требования.',
  existence_quote: 'Не найдена точная цитата, подтверждающая наличие системы.',
  read_dataset_evidence: 'У операции чтения и возвращаемых данных нет общего основания.',
  support_applicability_unknown:
    'Откройте «Проверить применимость ограничений» и укажите, относится ли условие к этому назначению.',
  mandatory_support_missing:
    'В обосновании недостаёт полной цитаты условия. Попросите исправить предложение.',
  support_semantic_review_required:
    'Подтвердите достаточность обоснования для применимого условия.',
  quote_not_in_referenced_fact: 'Цитата не совпадает дословно с указанным основанием.',
  responsibility_fact_not_cited: 'Не процитирована обязанность выбранного компонента.',
  selected_component_not_considered: 'Выбранный компонент пропущен при сравнении вариантов.',
  selected_requirement_not_cited: 'В обосновании нет цитаты выбранного требования.',
  different_selected_requirement: 'В ответе модели выбрано другое требование.',
  unknown_ref: 'Модель сослалась на неизвестное основание.',
  missing_explicit_call:
    'ИИ пропустил вызов из BRD или изменил его участников, направление или ссылку на требование. Сохранённая схема не изменилась.',
  paired_call_count:
    'В BRD указан общий контракт на два вызова. В предложении другое число вызовов с этим контрактом.',
  mirrored_read:
    'ИИ принял возврат данных за самостоятельный встречный вызов. Проверьте направление запроса и ответа.',
  ambiguous_call_contract:
    'По ссылкам на BRD не удалось однозначно определить параметры вызова. Сверьте адрес, протокол и порт.',
  unknown_reference:
    'ИИ сослался на требование, которого нет в выбранных источниках. Вариант не принят.',
  evidence_invalid: 'Не удалось подтвердить ссылки на основания в ответе модели.',
  schema_invalid: 'Ответ модели не соответствует формату предложения.',
  json_invalid: 'Модель вернула некорректный JSON.',
  rate_limited: 'Сервис модели ограничил частоту запросов (HTTP 429). Повторите позже.',
  unavailable: 'Сервис модели временно недоступен. Повторите позже.',
  connection: 'Не удалось установить соединение с сервисом модели. Проверьте подключение.',
  deadline_exceeded:
    'Истекло общее время подготовки предложения. В него входят ожидание в очереди и все попытки.',
  timeout: 'Истекло время ожидания ответа на один запрос к модели.',
  execution_interrupted: 'Подготовка предложения прервана.',
  proposal_execution_failed: 'Произошла ошибка при подготовке предложения.',
  empty_response: 'Модель вернула пустой ответ.',
  truncated_response: 'Модель вернула неполный ответ. Проверьте предел длины ответа в профиле.',
  invalid_response: 'Не удалось прочитать ответ модели.',
  refusal: 'Модель отказалась обработать запрос.',
  unsupported: 'Сервис модели не поддерживает выбранный формат ответа. Проверьте профиль модели.',
  rejected: 'Сервис модели отклонил запрос. Проверьте настройки подключения и ограничения модели.',
  cancelled: 'Запрос отменён.',
  budget_exhausted: 'Достигнут предел запросов на эту операцию.',
};
function sizeExplanation(value: string) {
  const size = /^context_too_large(?: estimated=(\d+) available=(\d+))?$/u.exec(value);
  if (size) {
    const count =
      size[1] && size[2]
        ? ' Оценка входа в токенах — ' + size[1] + ', доступно ' + size[2] + '.'
        : '';
    return (
      'Текст запроса с основаниями превысил входной лимит приложения. Этот запрос не отправлен модели.' +
      count +
      ' Уменьшите объём оснований или проверьте лимит профиля.'
    );
  }
  return undefined;
}

function cause(value: string) {
  if (value.startsWith('context_too_large')) return sizeExplanation(value);
  const [first, reason] = value.split(' ');
  const code = first?.replace(/:$/u, '');
  const key =
    code === 'evidence_invalid' && reason && Object.hasOwn(causes, reason) ? reason : code;
  return key && Object.hasOwn(causes, key) ? causes[key] : undefined;
}

function explanation(value: string) {
  const prefix = 'budget_exhausted ';
  if (!value.startsWith(prefix)) return cause(value);
  const lastFailure = cause(value.slice(prefix.length));
  return lastFailure ? causes['budget_exhausted'] + ' ' + lastFailure : causes['budget_exhausted'];
}

export function ProposalDiagnostic({ diagnostic }: { diagnostic: string }) {
  const known = discussionDiagnostics[diagnostic];
  if (typeof known === 'string') return known;
  const message = explanation(diagnostic);
  if (!message) return displayText(diagnostic);
  return (
    <>
      {message}
      <details>
        <summary>Код проверки</summary>
        <code>{displayText(diagnostic)}</code>
      </details>
    </>
  );
}
