import { z } from 'zod';
import { useState } from 'react';
import { zRefinementContent, zRefinementEvent } from '../../../shared/api/generated/zod.gen';
import type {
  RefinementEvent,
  RefinementReview,
} from '../../../shared/api/resources/requirement-refinements';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { Button } from '../../../shared/ui/button';
import { ReadableContent } from '../../../shared/ui/content/readable-content';
import { TaskLink } from '../../../shared/ui/navigation/task-link';
import { savedValue } from '../commands/saved-command';

type Content = RefinementEvent['content'];
const formSchema = z.object({
  content: zRefinementContent,
  reason: z.string(),
  editing: z.boolean(),
});
const draftSchema = formSchema.extend({ event: zRefinementEvent, version: z.number() });
type Draft = z.infer<typeof draftSchema>;
const fields: { name: keyof Content; label: string }[] = [
  { name: 'text', label: 'Предлагаемая формулировка со всеми условиями' },
  { name: 'reason', label: 'Причина изменения' },
  { name: 'scope', label: 'Принятая область' },
  { name: 'conditions', label: 'Условия и исключения' },
  { name: 'divergence', label: 'Расхождение с исходным правилом' },
  { name: 'open_remainder', label: 'Что остаётся открытым' },
];
export function RefinementProposal({
  event: remote,
  chatId,
  state,
  disabled,
  submit,
}: {
  event: RefinementEvent;
  chatId: string;
  state: RefinementReview;
  disabled: boolean;
  submit: (
    command: import('../../../shared/api/resources/requirement-refinements').RefinementCommand,
  ) => void;
}) {
  const { key } = useTaskScope();
  const store = savedValue(`requirement-refinement-draft:${chatId}`, draftSchema, key);
  const [draft, setDraft] = useState(() => {
    const legacy = savedValue(
      `requirement-refinement-draft:${remote.proposal_id}`,
      formSchema,
      key,
    ).read();
    return (
      store.read() ?? {
        event: remote,
        version: state.version,
        content: remote.content,
        reason: '',
        editing: false,
        ...legacy,
      }
    );
  });
  const { content, editing, event } = draft;
  const replaced = event.operation_id !== remote.operation_id || draft.version !== state.version;
  const current = state.current && !replaced;
  function update(next: Draft) {
    setDraft(next);
    store.save(next);
  }
  if (event.status !== 'proposed' && !replaced) return null;
  return (
    <article className="clarification-form" aria-label="Предложение редакции требования">
      {replaced && (
        <div role="alert">
          <p>
            В обсуждении появилась удалённая редакция. Локальная правка сохранена; скопируйте её
            перед переходом.
          </p>
          <Button
            variant="outline"
            disabled={disabled}
            onClick={() => {
              store.clear();
              setDraft({
                event: remote,
                version: state.version,
                content: remote.content,
                reason: '',
                editing: false,
              });
            }}
          >
            Перейти к удалённой редакции
          </Button>
        </div>
      )}
      {!state.current && (
        <p role="alert">
          Основание или обсуждение изменилось. Подготовьте новый вариант; прежний текст доступен для
          копирования.
        </p>
      )}
      <h3>Сравнение до / после</h3>
      <p>До: {event.basis.previous_text}</p>
      {fields.map(({ name, label }) =>
        editing ? (
          <label key={name}>
            {label}
            <textarea
              value={content[name]}
              readOnly={disabled}
              maxLength={10000}
              onChange={(e) =>
                update({ ...draft, content: { ...content, [name]: e.target.value } })
              }
            />
          </label>
        ) : (
          <div key={name}>
            <strong>{label}</strong>
            <ReadableContent text={event.content[name]} />
          </div>
        ),
      )}
      <details>
        <summary>Затронутые вопросы и основания</summary>
        {event.basis.analysis.questions.map((question) => (
          <p key={question.id}>
            {question.text} · {question.status === 'open' ? 'Открыт' : 'Имеет решение'}
          </p>
        ))}
        {(event.basis.related_refinements ?? []).map((anchor) => (
          <article key={anchor.id}>
            <TaskLink
              to={`/requirements?run=${anchor.run_id}&requirement=${anchor.requirement_id}`}
            >
              Согласованное основание · редакция {anchor.revision}
            </TaskLink>
            <ReadableContent text={anchor.content.text} />
            <p>Область: {anchor.content.scope}</p>
            <p>Условия: {anchor.content.conditions}</p>
          </article>
        ))}
        {event.basis.analysis.decisions.map((decision) => (
          <p key={decision.decision_id}>
            {decision.text} · редакция {decision.revision}
          </p>
        ))}
      </details>
      <RefinementActions
        draft={draft}
        update={update}
        current={current}
        replaced={replaced}
        disabled={disabled}
        submit={submit}
      />
      <p className="notice">
        Для уточнения через чат добавьте реплику и подготовьте новый вариант.
      </p>
    </article>
  );
}

function RefinementActions({
  draft,
  update,
  current,
  replaced,
  disabled,
  submit,
}: {
  draft: Draft;
  update: (draft: Draft) => void;
  current: boolean;
  replaced: boolean;
  disabled: boolean;
  submit: (
    command: import('../../../shared/api/resources/requirement-refinements').RefinementCommand,
  ) => void;
}) {
  const { content, reason, editing, event } = draft;
  const target = () => ({
    operation_id: crypto.randomUUID(),
    expected_version: draft.version,
    proposal_id: event.proposal_id,
  });
  return (
    <>
      <div className="button-row">
        {editing ? (
          <Button
            disabled={disabled || !current || Object.values(content).some((value) => !value.trim())}
            onClick={() => submit({ ...target(), action: 'refine', content })}
          >
            Сохранить новый вариант для рассмотрения
          </Button>
        ) : (
          <>
            <Button
              disabled={disabled || !current}
              onClick={() => submit({ ...target(), action: 'accept' })}
            >
              Согласовать редакцию требования
            </Button>
            <Button variant="outline" onClick={() => update({ ...draft, editing: true })}>
              Уточнить предложение
            </Button>
          </>
        )}
      </div>
      <label>
        Причина отказа
        <textarea
          value={reason}
          maxLength={10000}
          onChange={(e) => update({ ...draft, reason: e.target.value })}
        />
      </label>
      <Button
        variant="outline"
        disabled={disabled || replaced || !reason.trim()}
        onClick={() => submit({ ...target(), action: 'reject', reason })}
      >
        Отказаться с причиной
      </Button>
    </>
  );
}
