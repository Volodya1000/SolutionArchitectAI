import { DiscussionHandoff } from '../../proposals';
import { useState } from 'react';
import { z } from 'zod';
import { savedValue } from '../commands/saved-command';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import {
  useRefinementApi,
  refinementCommandSchema,
  type RefinementEvent,
  type RefinementCommand,
} from '../../../shared/api/resources/requirement-refinements';
import { Button } from '../../../shared/ui/button';
import { ReadableContent, OriginalText } from '../../../shared/ui/content/readable-content';
import { QueryError } from '../../../shared/ui/feedback/query-error';
import { TaskLink } from '../../../shared/ui/navigation/task-link';
import { RefinementProposal } from './refinement-proposal';
import { usePersistedCommand } from '../commands/use-persisted-command';

function useRefinementReview(chatId: string) {
  const scope = useTaskScope();
  const api = useRefinementApi();
  const client = useQueryClient();
  const queryKey = [...scope.key, 'requirement-refinement', chatId];
  const review = useQuery({ queryKey, queryFn: () => api.read(chatId), refetchInterval: 2000 });
  const receipt = savedValue('refinement-receipt:' + chatId, z.uuid(), scope.key);
  const [completed, setCompleted] = useState(() => receipt.read());
  const command = usePersistedCommand({
    key: `requirement-refinement:${chatId}`,
    schema: refinementCommandSchema,
    execute: (value) => api.execute(chatId, value),
    recover: async (id) =>
      (await api.read(chatId)).events.find((event) => event.operation_id === id) ?? null,
    onSuccess: async (event) => {
      receipt.save(event.operation_id);
      setCompleted(event.operation_id);
      await client.invalidateQueries({ queryKey });
    },
    onConflict: async () => {
      await client.invalidateQueries({ queryKey });
    },
  });
  const ownIds = [
    completed,
    command.pending?.operation_id,
    command.mutation.variables?.operation_id,
  ];
  const own = review.data?.events.findLast((event) => ownIds.includes(event.operation_id));
  const pending = command.mutation.isPending || command.pending !== null || review.isError;
  return { scope, review, command, own, pending };
}

export function RequirementRefinementReview({ chatId }: { chatId: string }) {
  const { scope, review, command, own, pending } = useRefinementReview(chatId);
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
      {review.isError && <QueryError error={review.error} retry={() => void review.refetch()} />}
      <CommandStatus command={command} />
      {last && (
        <RefinementProposal
          key={scope.key.join(':') + chatId + (own?.operation_id ?? '')}
          own={own}
          chatId={chatId}
          event={last}
          state={state}
          disabled={pending}
          submit={command.submit}
        />
      )}
      <RefinementReceipt event={last} />
      <DiscussionHandoff key={chatId} review={state} chatId={chatId} />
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
      {[
        ...new Set(
          event.basis.sources.flatMap((source) => (source.version_id ? [source.version_id] : [])),
        ),
      ].map((version) => (
        <TaskLink
          className="text-link"
          key={version}
          to={`/documents?version=${version}&addendum=1#brd-addendums`}
        >
          Подготовить дополнение к BRD
        </TaskLink>
      ))}
    </div>
  );
}

function CommandStatus({
  command,
}: {
  command: ReturnType<typeof usePersistedCommand<RefinementCommand, RefinementEvent>>;
}) {
  const { pending, recovery, mutation } = command;
  if (recovery.isError)
    return (
      <div role="alert">
        Не удалось проверить результат операции. Команда сохранена.
        <Button disabled={recovery.isFetching} onClick={() => void recovery.refetch()}>
          Повторить проверку результата
        </Button>
      </div>
    );
  return (
    <>
      {mutation.isError && <p role="alert">{mutation.error.message}</p>}
      {pending && (
        <div>
          <p role="status">
            Результат операции уточняется. Повтор использует прежний текст и ключ.
          </p>
          <Button
            disabled={mutation.isPending || recovery.isFetching}
            onClick={() => command.submit(pending)}
          >
            Повторить сохранённую команду
          </Button>
        </div>
      )}
    </>
  );
}
