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
          value={draft.text}
          required
          maxLength={8000}
          onChange={(event) => update({ ...draft, text: event.target.value })}
        />
      </label>
      <label className="field-label">
        Основание ответа
        <textarea
          value={draft.basis}
          required
          maxLength={8000}
          onChange={(event) => update({ ...draft, basis: event.target.value })}
        />
      </label>
      {allowAssumption && (
        <label className="checkbox-label">
          <input
            type="checkbox"
            checked={draft.kind === 'assumption'}
            onChange={(event) =>
              update({ ...draft, kind: event.target.checked ? 'assumption' : 'answer' })
            }
          />
          Принять как допущение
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
