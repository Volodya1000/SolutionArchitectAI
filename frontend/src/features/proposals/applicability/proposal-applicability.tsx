import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import {
  confirmApplicability,
  confirmApplicabilitySchema,
  proposalError,
  proposalOutcomeUnknown,
  proposalSource,
  readApplicability,
  type ApplicabilityView,
  type ConfirmApplicability,
  type ProposalView,
} from '../../../shared/api/proposals';
import { useTaskScope } from '../../../shared/api/task-context';
import { readStoredCommand, saveStoredCommand } from '../../../shared/storage/stored-command';
import { Button } from '../../../shared/ui/button';
import { displayText, sameDisplayText } from '../../../shared/ui/display-text';
import { OriginalText, ReadableContent } from '../../../shared/ui/readable-content';
import { proposalProgressKey } from '../hooks/use-proposal-queries';

type Choice = ApplicabilityView['rows'][number]['choice'];

export function ProposalApplicability({
  proposal,
  taskId,
}: {
  proposal: ProposalView;
  taskId: string;
}) {
  const { key: scopeKey } = useTaskScope();
  const [opened, setOpened] = useState(false);
  const review = useQuery({
    queryKey: [...scopeKey, 'applicability', taskId, proposal.proposal_id],
    queryFn: ({ signal }) => readApplicability(taskId, proposal.proposal_id, signal),
    enabled: opened,
    retry: false,
    staleTime: 0,
    gcTime: 0,
  });
  if (
    !proposal.applicability_review_available ||
    !['needs_input', 'ready'].includes(proposal.status)
  )
    return null;
  return (
    <section aria-label="Применимость ограничений">
      <h4>Применимость ограничений</h4>
      <p>
        Область этих условий требует решения архитектора. Полная цитата подтверждает источник;
        достаточность решения оценивает человек.
      </p>
      <Button
        variant="outline"
        onClick={() => {
          setOpened(true);
          void review.refetch();
        }}
      >
        Проверить применимость ограничений
      </Button>
      {opened && review.isPending && (
        <p role="status">Проверяем полный каталог и доступ к источникам…</p>
      )}
      {opened && review.isError && <p role="alert">{proposalError(review.error)}</p>}
      {opened && review.isSuccess && (
        <ApplicabilityForm
          key={`${review.data.snapshot_digest}:${review.data.review_digest}`}
          taskId={taskId}
          review={review.data}
        />
      )}
    </section>
  );
}

function useApplicabilityCommand(taskId: string, review: ApplicabilityView) {
  const { key: scopeKey } = useTaskScope();
  const client = useQueryClient();
  const key = `pending-applicability:${taskId}:${review.proposal_id}`;
  const [pending, setPending] = useState(() => readStoredCommand(key, confirmApplicabilitySchema));
  const mutation = useMutation({
    retry: false,
    mutationFn: async (command: ConfirmApplicability) => {
      saveStoredCommand(key, command);
      setPending(command);
      try {
        const value = await confirmApplicability(taskId, review.proposal_id, command);
        saveStoredCommand(key, null);
        setPending(null);
        return value;
      } catch (error) {
        if (!proposalOutcomeUnknown(error)) {
          saveStoredCommand(key, null);
          setPending(null);
        }
        throw error;
      }
    },
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({
          queryKey: proposalProgressKey(taskId, review.proposal_id, scopeKey),
        }),
        client.invalidateQueries({
          queryKey: [...scopeKey, 'proposal', taskId, review.proposal_id],
        }),
        client.invalidateQueries({
          queryKey: [...scopeKey, 'applicability', taskId, review.proposal_id],
        }),
      ]);
    },
  });
  return { pending, mutation };
}

function ApplicabilityForm({ review, taskId }: { review: ApplicabilityView; taskId: string }) {
  const [choices, setChoices] = useState<Choice[]>(() => review.rows.map((row) => row.choice));
  const [confirmed, setConfirmed] = useState(false);
  const { pending, mutation } = useApplicabilityCommand(taskId, review);
  const incomplete = choices.some(
    (choice) => choice.applicability !== 'unresolved' && !choice.reason.trim(),
  );
  const locked = mutation.isPending || pending !== null;
  return (
    <>
      <ApplicabilityHeader review={review} />
      <form
        className="proposal-form"
        onSubmit={(event) => {
          event.preventDefault();
          mutation.mutate(
            pending ?? {
              operation_id: crypto.randomUUID(),
              expected_version: review.base_version,
              snapshot_digest: review.snapshot_digest,
              expected_review_digest: review.review_digest,
              choices,
              confirm_catalogue: true,
            },
          );
        }}
      >
        <fieldset disabled={locked || !review.can_review}>
          <legend>Полный каталог неоднозначных условий</legend>
          <p>После обновления проверки рассмотрите условия и подтвердите весь каталог заново.</p>
          <p>
            Обязательные формальные правила проверяются отдельно и не могут быть исключены здесь.
            Новое либо изменённое основание требует новой проверки.
          </p>
          {review.rows.map((row, index) => (
            <ApplicabilityRow
              key={`${row.kind}:${row.id}`}
              row={row}
              taskId={taskId}
              version={review.base_version}
              choice={choices[index] ?? row.choice}
              onChange={(choice) => {
                setChoices((current) =>
                  current.map((old, position) => (position === index ? choice : old)),
                );
                setConfirmed(false);
              }}
            />
          ))}
          <label className="proposal-confirm">
            <input
              type="checkbox"
              checked={confirmed}
              onChange={(event) => {
                setConfirmed(event.target.checked);
              }}
            />
            Я рассмотрел весь показанный каталог для этого назначения
          </label>
        </fieldset>
        <ApplicabilityFeedback
          pending={pending !== null}
          error={mutation.error}
          result={mutation.data}
        />
        <Button
          type="submit"
          disabled={
            !review.can_review || mutation.isPending || (!pending && (!confirmed || incomplete))
          }
        >
          {pending ? 'Повторить подтверждение применимости' : 'Сохранить решение о применимости'}
        </Button>
      </form>
    </>
  );
}

function ApplicabilityRow({
  row,
  choice,
  onChange,
  taskId,
  version,
}: {
  row: ApplicabilityView['rows'][number];
  choice: Choice;
  onChange: (choice: Choice) => void;
  taskId: string;
  version: number;
}) {
  return (
    <fieldset>
      <legend>
        {displayText(row.title)} · редакция №{row.revision}
      </legend>
      <ReadableContent className="proposal-text" text={displayText(row.text)} />
      {row.sources.map((source) => (
        <div key={source.id}>
          {!sameDisplayText(source.quote, row.text) && (
            <blockquote>
              <ReadableContent text={displayText(source.quote)} />
            </blockquote>
          )}
          <a
            href={source.view_url ?? proposalSource(taskId, version, source.id)}
            target="_blank"
            rel="noreferrer"
          >
            {source.locator}
          </a>
          <OriginalText text={source.quote} label="Исходная цитата" />
        </div>
      ))}
      <p>
        {row.support_problem
          ? `Если условие применимо: ${row.support_problem}`
          : 'Полная цитата текущего основания есть. Это не доказательство выполнения условия.'}
      </p>
      <label>
        Область условия
        <select
          value={choice.applicability}
          onChange={(event) => {
            const applicability = event.target.value;
            if (
              applicability === 'applicable' ||
              applicability === 'not_applicable' ||
              applicability === 'unresolved'
            )
              onChange({ ...choice, applicability, semantic_reviewed: false });
          }}
        >
          <option value="unresolved">Не определена</option>
          <option value="applicable">Применимо к этому назначению</option>
          <option value="not_applicable">Не применимо к этому назначению</option>
        </select>
      </label>
      <label>
        Причина решения об области
        <textarea
          value={choice.reason}
          maxLength={2000}
          onChange={(event) => {
            onChange({ ...choice, reason: event.target.value });
          }}
        />
      </label>
      {choice.applicability === 'applicable' && (
        <label className="proposal-confirm">
          <input
            type="checkbox"
            checked={choice.semantic_reviewed}
            onChange={(event) => {
              onChange({ ...choice, semantic_reviewed: event.target.checked });
            }}
          />
          Я проверил достаточность обоснования для этого условия
        </label>
      )}
    </fieldset>
  );
}

function ApplicabilityHeader({ review }: { review: ApplicabilityView }) {
  return (
    <>
      <p>Требование: {displayText(review.requirement)}</p>
      <p>Назначение компонента: {displayText(review.target)}</p>
      <h5>Исходное обоснование предложения</h5>
      <ReadableContent className="proposal-text" text={review.rationale} />
      {review.actor_name && (
        <p>
          Область подтвердил: {review.actor_name} ·{' '}
          {review.decided_at && new Date(review.decided_at).toLocaleString('ru-RU')}
        </p>
      )}
    </>
  );
}

function ApplicabilityFeedback({
  pending,
  error,
  result,
}: {
  pending: boolean;
  error: unknown;
  result: ProposalView | undefined;
}) {
  return (
    <>
      {pending && (
        <p role="status">
          Результат подтверждения неизвестен. Повторите сохранённую команду без изменения решения.
        </p>
      )}
      {error !== null && <p role="alert">{proposalError(error)}</p>}
      {result !== undefined && (
        <p role="status">
          Решение об области сохранено.{' '}
          {result.status === 'ready'
            ? 'Предложение готово к отдельному принятию.'
            : 'Предложение требует уточнения; проверьте недостающие сведения.'}
        </p>
      )}
    </>
  );
}
