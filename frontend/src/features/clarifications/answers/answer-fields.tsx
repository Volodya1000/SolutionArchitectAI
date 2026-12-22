import type { AnswerDraft } from './answer-draft';
const assumptionLabels = {
  responsible: 'Ответственный',
  verification_condition: 'Условие проверки',
  consequences: 'Последствия',
  mitigation: 'Способ снижения риска',
} as const;
export function CurrentAnswerFields({
  factualResolution,
  draft,
  update,
  disabled,
}: {
  factualResolution: boolean;
  draft: AnswerDraft;
  update: (draft: AnswerDraft) => void;
  disabled: boolean;
}) {
  return (
    <>
      {factualResolution && (
        <p className="notice" role="status">
          Допущение не устраняет обязательный конфликт. Сохраните фактическое урегулирование;
          прежнее решение и риск останутся в истории.
        </p>
      )}
      <AnswerFields
        draft={factualResolution ? { ...draft, kind: 'answer' } : draft}
        update={update}
        disabled={disabled}
        allowAssumption={!factualResolution}
      />
    </>
  );
}

function AnswerFields({
  draft,
  update,
  disabled,
  allowAssumption,
}: {
  draft: AnswerDraft;
  update: (draft: AnswerDraft) => void;
  disabled: boolean;
  allowAssumption: boolean;
}) {
  return (
    <fieldset disabled={disabled} className="answer-fields">
      <label className="field-label">
        Ответ архитектора
        <textarea
          placeholder="Запишите решение своими словами"
          value={draft.text}
          required
          maxLength={8000}
          onChange={(event) => update({ ...draft, text: event.target.value })}
        />
      </label>
      <details className="answer-basis" open={draft.basis.length > 0 || undefined}>
        <summary>
          Добавить обоснование <span className="notice">· необязательно</span>
        </summary>
        <label className="field-label">
          Основание ответа
          <textarea
            value={draft.basis}
            placeholder="Например, ссылка на решение владельца процесса"
            maxLength={8000}
            onChange={(event) => update({ ...draft, basis: event.target.value })}
          />
        </label>
      </details>
      {allowAssumption && (
        <label className="checkbox-label assumption-option">
          <input
            type="checkbox"
            aria-label="Принять как допущение"
            checked={draft.kind === 'assumption'}
            onChange={(event) =>
              update({ ...draft, kind: event.target.checked ? 'assumption' : 'answer' })
            }
          />
          <span>
            Принять как допущение
            <small aria-hidden="true">
              Если ответа пока нет, укажите гипотезу и план проверки. Появится открытый риск.
            </small>
          </span>
        </label>
      )}
      {draft.kind === 'assumption' &&
        Object.entries(assumptionLabels).map(([field, label]) => (
          <label className="field-label" key={field}>
            {label}
            <textarea
              required
              value={draft[field as keyof typeof assumptionLabels]}
              onChange={(event) => update({ ...draft, [field]: event.target.value })}
            />
          </label>
        ))}
    </fieldset>
  );
}
