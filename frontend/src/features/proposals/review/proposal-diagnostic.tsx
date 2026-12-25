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
  unknown_reference:
    'ИИ сослался на требование, которого нет в выбранных источниках. Вариант не принят.',
  evidence_invalid: 'Не удалось подтвердить ссылки на основания в ответе модели.',
  schema_invalid: 'Ответ модели не соответствует формату предложения.',
  json_invalid: 'Модель вернула некорректный JSON.',
  rate_limited: 'Провайдер ограничил частоту запросов. Повторите позже.',
  deadline_exceeded: 'Закончилось время на подготовку предложения.',
  timeout: 'Модель не ответила вовремя.',
  budget_exhausted: 'Достигнут предел запросов на эту операцию.',
};
function explanation(value: string) {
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
  const [first, reason] = value.split(' ');
  const code = first?.replace(/:$/u, '');
  return causes[
    code === 'evidence_invalid' && reason && Object.hasOwn(causes, reason) ? reason : (code ?? '')
  ];
}
export function ProposalDiagnostic({ diagnostic }: { diagnostic: string }) {
  const known = discussionDiagnostics[diagnostic];
  if (known) return known;
  const message = explanation(diagnostic);
  if (!message || typeof message !== 'string') return displayText(diagnostic);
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
