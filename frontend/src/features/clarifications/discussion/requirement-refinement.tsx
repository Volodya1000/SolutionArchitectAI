import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import {
  useRefinementApi,
  refinementCommandSchema,
  type RefinementEvent,
} from '../../../shared/api/resources/requirement-refinements';
import { Button } from '../../../shared/ui/button';
import { ReadableContent, OriginalText } from '../../../shared/ui/content/readable-content';
import { QueryError } from '../../../shared/ui/feedback/query-error';
import { TaskLink } from '../../../shared/ui/navigation/task-link';
import { RefinementProposal } from './refinement-proposal';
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
        <div>
          <p role="status">
            Результат операции уточняется. Повтор использует прежний текст и ключ.
          </p>
          <Button
            disabled={command.mutation.isPending || command.recovery.isFetching}
            onClick={() => {
              if (command.pending) command.submit(command.pending);
            }}
          >
            Повторить сохранённую команду
          </Button>
        </div>
      )}
      {last && (
        <RefinementProposal
          key={scope.key.join(':') + chatId}
          chatId={chatId}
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
