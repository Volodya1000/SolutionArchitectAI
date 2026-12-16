import { z } from 'zod';
import { zRefinementContent } from '../../../shared/api/generated/zod.gen';
import { savedValue } from '../commands/saved-command';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import {
  useRefinementApi,
  refinementCommandSchema,
  type RefinementEvent,
  type RefinementReview,
} from '../../../shared/api/resources/requirement-refinements';
import { Button } from '../../../shared/ui/button';
import { ReadableContent, OriginalText } from '../../../shared/ui/content/readable-content';
import { QueryError } from '../../../shared/ui/feedback/query-error';
import { TaskLink } from '../../../shared/ui/navigation/task-link';
import { usePersistedCommand } from '../commands/use-persisted-command';

export function RequirementRefinementReview({ chatId }: { chatId: string }) {
  const scope = useTaskScope();
  const api = useRefinementApi();
  const client = useQueryClient();
  const queryKey = [...scope.key, 'requirement-refinement', chatId];
  const review = useQuery({ queryKey, queryFn: () => api.read(chatId), refetchInterval: 2000 });
  const command = usePersistedCommand({
    key: `requirement-refinement:${chatId}`,
    schema: refinementCommandSchema,
    execute: (value) => api.execute(chatId, value),
    recover: async (id) =>
      (await api.read(chatId)).events.find((event) => event.operation_id === id) ?? null,
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey });
    },
    onConflict: async () => {
      await client.invalidateQueries({ queryKey });
    },
  });
  if (!review.data)
    return review.isError ? (
      <QueryError
        error={review.error}
        retry={() => {
          void review.refetch();
        }}
      />
    ) : (
      <p role="status">Загружаем редакции требования…</p>
    );
  const pending = command.mutation.isPending || command.pending !== null;
  const state = review.data;
  const last = state.events.at(-1);
  const target = () => ({ operation_id: crypto.randomUUID(), expected_version: state.version });
  return (
    <section className="surface-card" aria-label="Согласование редакции требования">
      <h2>Редакция требования</h2>
      <p className="notice">
        Согласование сохраняет отдельную редакцию. Дополнение к BRD потребует отдельного
        рассмотрения и подтверждения. Открытые вопросы остаются открытыми.
      </p>
      <h3>Действующая формулировка</h3>
      <ReadableContent text={state.basis.previous_text} />
      {state.basis.sources.map((source) => (
        <OriginalText
          key={`${source.version_id}:${source.fragment_id}`}
          text={source.quote}
          label="Подлинная цитата BRD"
        />
      ))}
      {command.mutation.isError && (
        <QueryError
          error={command.mutation.error}
          retry={() => {
            if (command.pending) command.submit(command.pending);
          }}
        />
      )}
      {command.pending && (
        <p role="status">Результат операции уточняется. Повтор использует прежний текст и ключ.</p>
      )}
      {last?.status === 'proposed' && (
        <RefinementProposal
          key={last.proposal_id}
          event={last}
          state={state}
          disabled={pending}
          submit={command.submit}
        />
      )}
      <RefinementReceipt event={last} />
      <Button
        disabled={!state.last_message_id || !state.basis.sources_current || pending}
        onClick={() => {
          if (state.last_message_id)
            command.submit({
              ...target(),
              action: 'prepare',
              last_message_id: state.last_message_id,
            });
        }}
      >
        Подготовить новый вариант из обсуждения
      </Button>
      <details>
        <summary>История рассмотрения ({state.history.length})</summary>
        {state.history.map((event) => (
          <article key={event.operation_id}>
            <strong>
              {event.status === 'accepted'
                ? 'Согласовано'
                : event.status === 'rejected'
                  ? 'Отклонено'
                  : 'Предложение'}{' '}
              · {event.author} · {new Date(event.created_at).toLocaleString('ru-RU')}
            </strong>
            <ReadableContent text={event.content.text} />
            {event.reason && <p>Причина отказа: {event.reason}</p>}
          </article>
        ))}
      </details>
    </section>
  );
}

type Content = RefinementEvent['content'];
const draftSchema = z.object({
  content: zRefinementContent,
  reason: z.string(),
  editing: z.boolean(),
});
type Draft = z.infer<typeof draftSchema>;
const fields: { name: keyof Content; label: string }[] = [
  { name: 'text', label: 'Предлагаемая формулировка со всеми условиями' },
  { name: 'reason', label: 'Причина изменения' },
  { name: 'scope', label: 'Принятая область' },
  { name: 'conditions', label: 'Условия и исключения' },
  { name: 'divergence', label: 'Расхождение с исходным правилом' },
  { name: 'open_remainder', label: 'Что остаётся открытым' },
];
function RefinementProposal({
  event,
  state,
  disabled,
  submit,
}: {
  event: RefinementEvent;
  state: RefinementReview;
  disabled: boolean;
  submit: (
    command: import('../../../shared/api/resources/requirement-refinements').RefinementCommand,
  ) => void;
}) {
  const { key } = useTaskScope();
  const store = savedValue(`requirement-refinement-draft:${event.proposal_id}`, draftSchema, key);
  const [draft, setDraft] = useState(
    () => store.read() ?? { content: event.content, reason: '', editing: false },
  );
  const { content, reason, editing } = draft;
  function update(next: Draft) {
    setDraft(next);
    store.save(next);
  }
  const target = () => ({
    operation_id: crypto.randomUUID(),
    expected_version: state.version,
    proposal_id: event.proposal_id,
  });
  return (
    <article className="clarification-form" aria-label="Предложение редакции требования">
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
              readOnly={!state.current}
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
      <div className="button-row">
        {editing ? (
          <Button
            disabled={
              disabled || !state.current || Object.values(content).some((value) => !value.trim())
            }
            onClick={() => submit({ ...target(), action: 'refine', content })}
          >
            Сохранить новый вариант для рассмотрения
          </Button>
        ) : (
          <>
            <Button
              disabled={disabled || !state.current}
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
        disabled={disabled || !reason.trim()}
        onClick={() => submit({ ...target(), action: 'reject', reason })}
      >
        Отказаться с причиной
      </Button>
      <p className="notice">
        Для уточнения через чат добавьте реплику и подготовьте новый вариант.
      </p>
    </article>
  );
}

function RefinementReceipt({ event }: { event: RefinementEvent | undefined }) {
  if (!event?.receipt) return null;
  return (
    <div role="status">
      <p>
        Уточнение согласовано · {event.author} ·{' '}
        {new Date(event.created_at).toLocaleString('ru-RU')}. Дополнение этой операцией не
        создаётся.
      </p>
      {event.basis.sources
        .filter((source) => source.version_id)
        .map((source) => (
          <TaskLink
            className="text-link"
            key={source.version_id}
            to={`/documents?version=${source.version_id}&addendum=1#brd-addendums`}
          >
            Подготовить дополнение к BRD
          </TaskLink>
        ))}
    </div>
  );
}
